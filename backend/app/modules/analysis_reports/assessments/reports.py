from html import escape


def report_html(saved):
    result = saved["result"]
    notes = []

    def text(value):
        return escape(str(value if value is not None else "Not assessed"), quote=True)

    def citations(items, source=None):
        links = []
        turns = {row["id"]: row for row in (source or {}).get("turns", [])}
        for item in items:
            turn = item.get("turn") or turns.get(item.get("turn_id"))
            location = item.get("location") or item.get("section_id") or item.get("turn_id") or "Job requirement"
            body = f'<strong>{text(location)}</strong><blockquote>{text(item["quote"])}</blockquote>'
            if turn:
                body += f'<p>{text(turn["speaker"])} · {text(turn["start_ms"])}–{text(turn["end_ms"])} ms</p><p>{text(turn["text"])}</p>'
            notes.append(body)
            links.append(f'<a href="#evidence-{len(notes)}">[{len(notes)}]</a>')
        return " ".join(links) or "<span class=muted>No cited evidence</span>"

    def findings(title, rows):
        body = "".join(f'<li><strong>{text(row["title"])}</strong><p>{text(row["reason"])}</p>{citations(row["evidence"])}</li>' for row in rows)
        return f'<section><h2>{text(title)}</h2><ul>{body}</ul></section>' if body else f'<section><h2>{text(title)}</h2><p>No findings in this category.</p></section>'

    sections = [f'<header><p class=muted>CANDIDATE ASSESSMENT {"· DUMMY INTERVIEW" if result["interview"]["synthetic"] else ""}</p>'
                f'<h1>{text(result["candidate"]["name"])}</h1><p>{text(result["job"]["title"])} · Job version {text(result["job"]["version"])}</p>'
                f'<p>Interview: {text(result["interview"]["scheduled_at"])}<br>Saved: {text(saved["saved_at"])}</p></header>',
                f'<section><h2>{text(result["position"])}</h2><p>{text(result["position_reason"])}</p></section>',
                f'<section><h2>CV screening</h2><p>Weighted score: <strong>{text(result["cv_score"]["total_score"])}/100</strong> · '
                f'{text(result["cv_model"]["provider"])} / {text(result["cv_model"]["model"])}</p><table><thead><tr><th>Dimension</th><th>Score / weight</th><th>Reason / evidence</th></tr></thead><tbody>']
    for key, value in result["cv_score"]["dimensions"].items():
        evidence = [value["evidence"]] if value.get("evidence") else []
        sections.append(f'<tr><td>{text(key.replace("_", " "))}</td><td>{text(value["score"])} / {text(value["weight"])}%</td>'
                        f'<td>{text(value["reason"])} {citations(evidence)}</td></tr>')
    sections.append('</tbody></table></section>')
    sections.extend([findings("Strengths", result["strengths"]), findings("Gaps and further verification", result["gaps"])])
    qa = result["analyses"]["qa"]
    sections.append(f'<section><h2>Interview questions and answers</h2><p>{text(qa["result"]["summary"])}</p>')
    for pair in qa["result"]["pairs"]:
        sections.append(f'<article><h3>{text(pair["question"])}</h3>{citations(pair["question_evidence"], qa["source"])}'
                        f'<p>{text(pair["answer"])}</p>{citations(pair["answer_evidence"], qa["source"])}')
        for follow_up in pair["follow_ups"]:
            sections.append(f'<p><strong>Follow-up:</strong> {text(follow_up["question"])} {citations(follow_up["question_evidence"], qa["source"])}</p>'
                            f'<p>{text(follow_up["answer"])} {citations(follow_up["answer_evidence"], qa["source"])}</p>')
        for key in ["relevance", "accuracy", "completeness", "clarity"]:
            value = pair[key]
            sections.append(f'<p><strong>{text(key)}: {text(value["score"])}</strong> — {text(value["reason"])} {citations(value["evidence"], qa["source"])}</p>')
        sections.append('</article>')
    sections.append('</section><section><h2>Job requirement coverage</h2><ul>')
    for item in result["coverage"]:
        sections.append(f'<li>{text(item["status"])} — {text(item["requirement"])} {citations(item["evidence"], qa["source"])}</li>')
    sections.append('</ul></section>')
    if result["interview_scores"]:
        sections.append('<section><h2>Interview performance dimensions</h2>')
        for key, item in result["interview_scores"].items():
            sections.append(f'<p><strong>{text(key.replace("_", " "))}: {text(item["score"])}</strong> — {text(item["reason"])} '
                            f'{citations(item["evidence"], result["analyses"]["scores"]["source"])}</p>')
        sections.append('</section>')
    if "claims" in result["analyses"]:
        claims = result["analyses"]["claims"]
        sections.append(f'<section><h2>CV claim verification</h2><p>{text(claims["result"]["summary"])}</p>')
        for claim in claims["result"]["claims"]:
            sections.append(f'<article><h3>{text(claim["status"])}: {text(claim["claim"])}</h3><p>{text(claim["reason"])}</p>'
                            f'{citations([claim["cv_evidence"]], claims["source"])} {citations(claim["transcript_evidence"], claims["source"])}'
                            f'<p>Follow-up: {text(claim["follow_up"])}</p></article>')
        sections.append('</section>')
    if "quality" in result["analyses"]:
        quality = result["analyses"]["quality"]
        sections.append(f'<section><h2>Interview quality</h2><p>{text(quality["result"]["summary"])}</p>')
        for item in quality["result"]["questions"]:
            sections.append(f'<p><strong>{text(item["value"])}: {text(item["question"])}</strong> — {text(item["reason"])} {citations(item["evidence"], quality["source"])}</p>')
        balance = quality["result"]["speaking_balance"]
        sections.append(f'<p>Approximate transcript word share: interviewer {text(balance["word_share"]["interviewer"])}%; candidate {text(balance["word_share"]["candidate"])}%. {text(balance["timing_note"])}</p>')
        for item in quality["result"]["improvements"]:
            sections.append(f'<p><strong>{text(item["recommendation"])}</strong> — {text(item["reason"])} '
                            f'{citations(item["evidence"], quality["source"])} {text(item["job_requirement"] or "")}</p>')
        sections.append('</section>')
    sections.append('<section><h2>Evidence appendix</h2><ol>')
    sections.extend(f'<li id="evidence-{index}">{body}</li>' for index, body in enumerate(notes, 1))
    sections.append('</ol></section><section><h2>Source readiness and method</h2>')
    for kind, value in result["provenance"].items():
        sections.append(f'<p>{text(kind)}: {text(value["status"])} · {text(value["provider"] or "")} / {text(value["model"] or "")}</p>')
    sections.extend(f'<p>{text(warning)}</p>' for warning in result["warnings"])
    sections.append(f'<p>{text(result["method"])}</p><p>Human review required. This report does not make hiring decisions. '
                    f'No automatic overall hiring score is calculated. Report snapshot: {text(saved["source_hash"])}</p></section>')
    style = 'body{font:15px/1.6 system-ui,sans-serif;color:#1e293b;max-width:960px;margin:2rem auto;padding:0 1.5rem}h1,h2,h3{line-height:1.25}section{margin:1.5rem 0;border-top:1px solid #cbd5e1;padding-top:1rem}table{width:100%;border-collapse:collapse}td,th{border:1px solid #cbd5e1;padding:.6rem;text-align:left;vertical-align:top}p,li,blockquote{white-space:pre-wrap;overflow-wrap:anywhere}blockquote{border-left:3px solid #0f766e;padding-left:1rem;margin:.6rem 0}.muted{color:#475569}a{color:#0f766e}article{margin:1rem 0} @media print{body{margin:0;max-width:none;font-size:10pt}a{color:inherit}h2,h3{break-after:avoid}tr,blockquote{break-inside:avoid}@page{size:A4;margin:15mm}}'
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' + \
           '<title>Candidate assessment</title><style>' + style + '</style></head><body>' + ''.join(sections) + '</body></html>'
