"""Bounded, static rendering for read-only meeting timelines."""
from html import escape

PAGE_SIZE = 50


def page_html(rows, headers, page=1):
    rows = rows or []
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    try:
        page = max(1, min(pages, int(page or 1)))
    except (ValueError, TypeError, OverflowError):
        page = 1
    start = (page - 1) * PAGE_SIZE
    visible = rows[start:start + PAGE_SIZE]
    caption = f'共 {len(rows)} 条 · 第 {page}/{pages} 页'
    if visible:
        caption += f' · 显示第 {start + 1}–{start + len(visible)} 条'
    head = ''.join('<th scope="col">' + escape(str(h)) + '</th>' for h in headers)
    body = []
    for row in visible:
        cells = list(row)[:len(headers)]
        cells += [''] * (len(headers) - len(cells))
        body.append('<tr>' + ''.join('<td>' + escape('' if c is None else str(c)) + '</td>' for c in cells) + '</tr>')
    if not body:
        body.append(f'<tr><td colspan="{len(headers)}">暂无匹配详情。</td></tr>')
    # A plain HTML table has no grid observers, virtual rows, or editable cells.
    value = '''<style>
    .meeting-timeline-scroll{max-height:480px;overflow:auto;contain:content}
    .meeting-timeline-table{border-collapse:collapse;width:100%;min-width:850px;table-layout:fixed;font-size:13px}
    .meeting-timeline-table th,.meeting-timeline-table td{border:1px solid #dfe6ed;padding:8px;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere;text-align:left}
    .meeting-timeline-table th{background:#edf4f9}
    .meeting-timeline-table th:nth-child(1),.meeting-timeline-table th:nth-child(2){width:70px}
    .meeting-timeline-table th:nth-child(3){width:130px}
    .meeting-timeline-table th:nth-child(4){width:85px}
    </style>'''
    value += '<p>' + caption + '。可翻页查看全部条目。</p>'
    value += '<div class="meeting-timeline-scroll"><table class="meeting-timeline-table"><thead><tr>' + head + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>'
    return value, page


def build_timeline(gr, headers):
    rows = gr.State([])
    with gr.Row():
        previous = gr.Button('上一页', size='sm')
        page = gr.Number(value=1, precision=0, minimum=1, label='详情页码')
        following = gr.Button('下一页', size='sm')
    view = gr.HTML(page_html([], headers)[0])
    rows.change(lambda data: page_html(data, headers, 1), [rows], [view, page], queue=False, api_name=False)
    page.input(lambda data, n: page_html(data, headers, n), [rows, page], [view, page], queue=False, api_name=False)
    previous.click(lambda data, n: page_html(data, headers, (n or 1) - 1), [rows, page], [view, page], queue=False, api_name=False)
    following.click(lambda data, n: page_html(data, headers, (n or 1) + 1), [rows, page], [view, page], queue=False, api_name=False)
    return rows
