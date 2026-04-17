"""
邮件 HTML 模板
"""
from typing import List, Dict, Any


def build_email_html(movies: List[Dict[str, Any]], task_id: int) -> str:
    """
    构建邮件 HTML 内容
    movies: 影片列表，每个包含 code, actor, title, release_date, homepage, magnet, cid
    """
    movie_blocks = []
    
    for movie in movies:
        block = f'''
        <table style="width:100%; max-width:800px; margin:20px auto; border-collapse:collapse; border:1px solid #ddd; font-family:Arial,sans-serif;">
            <tr>
                <td colspan="2" style="padding:0;">
                    <img src="cid:{movie['cid']}" alt="{movie['code']}" style="width:100%; height:auto; display:block;" />
                </td>
            </tr>
            <tr style="background:#f5f5f5;">
                <td style="padding:12px; font-weight:bold; width:100px;">番号</td>
                <td style="padding:12px; font-size:18px; color:#333;">{movie['code']}</td>
            </tr>
            <tr>
                <td style="padding:12px; font-weight:bold;">演员</td>
                <td style="padding:12px;">{movie['actor'] or '-'}</td>
            </tr>
            <tr style="background:#f5f5f5;">
                <td style="padding:12px; font-weight:bold;">标题</td>
                <td style="padding:12px;">{movie['title'] or '-'}</td>
            </tr>
            <tr>
                <td style="padding:12px; font-weight:bold;">发行日期</td>
                <td style="padding:12px;">{movie['release_date'] or '-'}</td>
            </tr>
            <tr style="background:#f5f5f5;">
                <td style="padding:12px; font-weight:bold;">详情页</td>
                <td style="padding:12px;">
                    <a href="{movie['homepage']}" style="color:#0066cc;">{movie['homepage']}</a>
                </td>
            </tr>
            <tr>
                <td style="padding:12px; font-weight:bold;">磁力链接</td>
                <td style="padding:12px; word-break:break-all; font-size:11px;">
                    <a href="{movie['magnet']}" style="color:#0066cc; text-decoration:none;">{movie['magnet']}</a>
                </td>
            </tr>
        </table>
        '''
        movie_blocks.append(block)
    
    html = f'''
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>JavGet 任务 #{task_id}</title>
    </head>
    <body style="background:#f0f0f0; padding:20px;">
        <div style="max-width:800px; margin:0 auto;">
            <h1 style="text-align:center; color:#333; font-family:Arial,sans-serif;">
                JavGet 任务 #{task_id} - 新增 {len(movies)} 部
            </h1>
            {''.join(movie_blocks)}
            <p style="text-align:center; color:#999; font-size:12px; margin-top:30px;">
                本邮件由 JavGet 自动发送
            </p>
        </div>
    </body>
    </html>
    '''
    
    return html
