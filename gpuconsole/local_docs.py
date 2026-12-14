"""Authenticated, local-only guide viewer. No repository redirect or remote assets."""
import html
from pathlib import Path
import re

GUIDES = {
    'nim-china-deployment': '国内 NIM 部署',
    'multi-node-model-pool': '服务器节点与模型接入',
    'mig-quantity-selector': 'MIG分区方案选择',
    'resource-allocation': '暂停释放GPU资源',
    'mig-maintenance-state': 'MIG维护权限与当前布局',
}


def document_page(slug):
    if slug not in GUIDES:
        raise FileNotFoundError(slug)
    text = (Path(__file__).resolve().parent.parent / 'doc' / (slug + '.md')).read_text()
    # Local viewer never exposes repository URLs, including inside fenced examples.
    text = re.sub(r'https?://github\.com/[^\s)<>]+', 'SOURCE_REPOSITORY', text)
    output, code = [], False
    for line in text.splitlines():
        if line.startswith('```'):
            output.append('</code></pre>' if code else '<pre><code>')
            code = not code
            continue
        escaped = html.escape(line)
        if code:
            output.append(escaped + '\n')
        elif line.startswith('#') and (m := re.match(r'^(#{1,6}) (.*)', line)):
            output.append(f'<h{len(m[1])}>{html.escape(m[2])}</h{len(m[1])}>')
        elif line:
            escaped = re.sub(r'`([^`]+)`', r'<code>\1</code>', escaped)
            escaped = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', escaped)
            # Only known local documents become clickable links.
            escaped = re.sub(r'\[([^]]+)\]\(([-a-z0-9]+)\.md\)',
                             lambda m: '<a href="/guide/' + m[2] + '">' + m[1] + '</a>' if m[2] in GUIDES else m[1], escaped)
            output.append('<p>' + escaped + '</p>')
    if code:
        output.append('</code></pre>')
    nav = ' · '.join('<a href="/guide/' + key + '">' + title + '</a>' for key, title in GUIDES.items())
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + GUIDES[slug] + ' · GPU Harbor</title><style>body{background:#14201b;color:#e0e9e3;font:16px/1.8 system-ui;max-width:1000px;margin:40px auto;padding:0 24px}a{color:#c4f18c}nav{padding-bottom:24px;border-bottom:1px solid #425549}pre{background:#0b1510;padding:18px;overflow:auto}code{font-family:ui-monospace,monospace}p{overflow-wrap:anywhere}</style>'
            '<nav><a href="/#resources">返回GPU Harbor</a><br>' + nav + '</nav><main>' + ''.join(output) + '</main></html>')
