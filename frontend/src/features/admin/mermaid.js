export async function renderMermaid(id, source) {
  const { default: mermaid } = await import('mermaid')
  mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true })
  const { svg } = await mermaid.render(id, source)
  return svg
}
