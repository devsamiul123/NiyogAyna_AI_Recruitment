from datetime import timezone
import json
import re
from urllib.parse import quote, urlsplit
import httpx
from app.modules.jobs.publishing.service import blogger_content


class PublishingError(Exception):
    def __init__(self, message, retryable=False, uncertain=False, write_rejected=False):
        self.message, self.retryable, self.uncertain = message, retryable, uncertain
        self.write_rejected = write_rejected
        super().__init__(message)


def record_key(key):
    alphabet = "234567abcdefghijklmnopqrstuvwxyz"
    value = int(key[:16], 16) & ((1 << 63) - 1)
    return "".join(alphabet[(value >> shift) & 31] for shift in range(60, -1, -5))


def bluesky_identifier(value):
    identifier = value.strip()
    if identifier.startswith('@') and re.fullmatch(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+', identifier[1:]):
        identifier = identifier[1:]
    if not identifier or '://' in identifier or identifier.startswith('@'):
        raise PublishingError("Set BLUESKY_IDENTIFIER to your account handle without @, or its sign-in email")
    return identifier


def safe_url(value):
    parsed = urlsplit(value or "")
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or len(value) > 2000:
        raise PublishingError("The platform returned an invalid publication URL", uncertain=True)
    return value


class PostingPlatforms:
    def __init__(self, client, settings):
        self.client, self.settings = client, settings

    async def request(self, method, url, write=False, **options):
        try:
            async with self.client.stream(method, url, **options) as response:
                raw = bytearray()
                async for part in response.aiter_bytes():
                    raw.extend(part)
                    if len(raw) > 2 * 1024 * 1024:
                        raise PublishingError("Platform response exceeds processing limits", uncertain=write)
                if response.status_code in {401, 403}:
                    raise PublishingError("Platform access denied; check server credentials and posting permissions", write_rejected=write)
                if response.status_code == 429:
                    raise PublishingError("Platform rate limit reached; retry later", retryable=True, write_rejected=write)
                if response.status_code >= 500:
                    raise PublishingError("Platform temporarily unavailable", retryable=True, uncertain=write)
                if response.status_code >= 400:
                    if response.status_code in {400, 404}:
                        try:
                            data = json.loads(raw)
                        except ValueError:
                            data = {}
                        if data.get("error") == "RecordNotFound":
                            return None
                        if url.endswith('/com.atproto.server.createSession'):
                            errors = {
                                "InvalidEmail": "Bluesky rejected the sign-in email; set BLUESKY_IDENTIFIER to your handle without @ or your account email",
                                "InvalidIdentifier": "Bluesky identifier is invalid; use the account handle without @ or its sign-in email",
                                "AuthenticationRequired": "Bluesky login failed; check the account identifier and app password",
                                "InvalidPassword": "Bluesky login failed; check BLUESKY_APP_PASSWORD",
                                "AuthFactorTokenRequired": "Bluesky requires additional authentication; use an account app password",
                                "AccountTakedown": "Bluesky account access is restricted; review the account status",
                            }
                            if data.get("error") in errors:
                                raise PublishingError(errors[data["error"]])
                    raise PublishingError("Platform rejected the post; check configuration and approved content", write_rejected=write)
                if response.status_code == 204:
                    return {}
                try:
                    return json.loads(raw)
                except ValueError:
                    raise PublishingError("Platform response could not be read", uncertain=write) from None
        except httpx.TransportError:
            raise PublishingError("Platform connection failed", retryable=True, uncertain=write) from None

    async def bluesky_session(self, destination, service):
        settings = self.settings
        parsed = urlsplit(service)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
            raise PublishingError("Configure an HTTPS Bluesky PDS origin")
        identifier = bluesky_identifier(destination)
        if identifier != bluesky_identifier(settings.bluesky_identifier) or service != settings.bluesky_service_url:
            raise PublishingError("Bluesky destination changed; restore the original server configuration")
        result = await self.request("POST", service.rstrip("/") + "/xrpc/com.atproto.server.createSession",
                                    json={"identifier": identifier, "password": settings.bluesky_app_password.get_secret_value()})
        if not isinstance(result, dict) or not result.get("did", "").startswith("did:") or not result.get("accessJwt"):
            raise PublishingError("Bluesky authentication could not complete")
        return result["did"], {"Authorization": "Bearer " + result["accessJwt"]}

    async def blogger_auth(self, destination):
        settings = self.settings
        if destination != settings.blogger_blog_id:
            raise PublishingError("Blogger destination changed; restore the original server configuration")
        result = await self.request("POST", "https://oauth2.googleapis.com/token", data={
            "client_id": settings.blogger_client_id, "client_secret": settings.blogger_client_secret.get_secret_value(),
            "refresh_token": settings.blogger_refresh_token.get_secret_value(), "grant_type": "refresh_token",
        })
        if not isinstance(result, dict) or not result.get("access_token"):
            raise PublishingError("Blogger authorization could not complete; check the refresh token")
        return {"Authorization": "Bearer " + result["access_token"]}

    async def blogger_find(self, destination, key, headers):
        label = "niyogayna-" + key
        base = "https://www.googleapis.com/blogger/v3/blogs/" + destination + "/posts"
        result = await self.request("GET", base, headers=headers, params={"labels": label, "status": "live", "maxResults": 2})
        items = [item for item in result.get("items", []) if label in item.get("labels", [])]
        if len(items) > 1 or result.get("nextPageToken"):
            raise PublishingError("Multiple matching Blogger posts require manual review", uncertain=True)
        return items[0] if items else None

    async def publish(self, post, mark_sent):
        key = post.id.hex
        if post.platform == "bluesky":
            did, headers = await self.bluesky_session(post.destination, post.service_url)
            base = post.service_url.rstrip("/") + "/xrpc/"
            rkey = record_key(key)
            params = {"repo": did, "collection": "app.bsky.feed.post", "rkey": rkey}
            if post.remote_sent:
                found = await self.request("GET", base + "com.atproto.repo.getRecord", headers=headers, params=params)
                if found:
                    return {"remote_id": found["uri"], "post_url": "https://bsky.app/profile/" + quote(did, safe=":") + "/post/" + rkey}
            if not post.input_title:
                raise PublishingError("Original post not found; closed or changed jobs cannot be reposted", uncertain=True)
            link = post.application_url
            form = post.google_form_url
            links = link + ("\n" + form if form else "")
            title = " ".join(post.input_title.split())
            available = 300 - len(links) - 2
            if available < 1:
                raise PublishingError("Application link exceeds the Bluesky limit")
            title = title if len(title) <= available else title[:available - 1].rstrip() + "…"
            text = title + "\n\n" + links
            start = len((title + "\n\n").encode("utf-8"))
            stamp = post.created_at.replace(tzinfo=timezone.utc) if post.created_at.tzinfo is None else post.created_at
            record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": stamp.isoformat(), "facets": [
                {"index": {"byteStart": start, "byteEnd": start + len(link.encode("utf-8"))},
                 "features": [{"$type": "app.bsky.richtext.facet#link", "uri": link}]},
            ]}
            if form:
                form_start = start + len(link.encode("utf-8")) + 1
                record["facets"].append({"index": {"byteStart": form_start, "byteEnd": len(text.encode("utf-8"))},
                                         "features": [{"$type": "app.bsky.richtext.facet#link", "uri": form}]})
            await mark_sent()
            result = await self.request("POST", base + "com.atproto.repo.putRecord", write=True, headers=headers, json={**params, "record": record})
            if not result or not result.get("uri"):
                raise PublishingError("Bluesky confirmation was unavailable", uncertain=True)
            return {"remote_id": result["uri"], "post_url": "https://bsky.app/profile/" + quote(did, safe=":") + "/post/" + rkey}
        headers = await self.blogger_auth(post.destination)
        found = await self.blogger_find(post.destination, key, headers)
        if found:
            return {"remote_id": str(found["id"]), "post_url": safe_url(found.get("url"))}
        if post.remote_sent:
            raise PublishingError("Blogger publication is unconfirmed; retry only reconciles the existing request", uncertain=True)
        await mark_sent()
        result = await self.request("POST", "https://www.googleapis.com/blogger/v3/blogs/" + post.destination + "/posts",
                                    write=True, headers=headers, params={"isDraft": "false"}, json={
                                        "kind": "blogger#post", "title": post.input_title,
                                        "content": blogger_content(post.input_body, post.application_url, post.google_form_url),
                                        "labels": ["niyogayna-" + key],
                                    })
        if not result or not result.get("id"):
            raise PublishingError("Blogger confirmation was unavailable", uncertain=True)
        return {"remote_id": str(result["id"]), "post_url": safe_url(result.get("url"))}

    async def remove(self, cleanup):
        if cleanup.platform == "bluesky":
            did, headers = await self.bluesky_session(cleanup.destination, cleanup.service_url)
            await self.request("POST", cleanup.service_url.rstrip("/") + "/xrpc/com.atproto.repo.deleteRecord", headers=headers,
                               json={"repo": did, "collection": "app.bsky.feed.post", "rkey": record_key(cleanup.posting_key)})
        else:
            headers = await self.blogger_auth(cleanup.destination)
            found = await self.blogger_find(cleanup.destination, cleanup.posting_key, headers)
            if found:
                await self.request("DELETE", "https://www.googleapis.com/blogger/v3/blogs/" + cleanup.destination + "/posts/" + str(found["id"]), headers=headers)
