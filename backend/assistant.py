"""Role-scoped service desk answers and optional local language model suggestions."""
from datetime import datetime, timedelta
import json
import os
import re
from urllib.request import Request, urlopen

from backend.v2_features import LOCAL_TIME

PROMPTS = {
    'elder': ['我有哪些预约？', '今天有服务吗？', '上门前需要准备什么？', '我的投诉处理到哪了？'],
    'family': ['家人有哪些预约？', '明天的服务安排', '给我一些预约建议', '查看我的投诉记录'],
    'worker': ['今天有哪些任务？', '看看待接工单', '我今天的考勤状态？', '给我一些排班建议'],
    'admin': ['看看我的办理记录', '有哪些超时待派工单？', '今天有哪些服务？', '给我一些派单建议'],
}
NUM = re.compile(r'(?<!\w)YL[-－\s]*(\d{1,12})(?!\d)', re.IGNORECASE | re.ASCII)


def intent(question, role, previous='orders'):
    if NUM.search(question):
        return 'orders'
    if role in ('elder', 'family') and '投诉' in question:
        return 'complaints'
    if role in ('admin', 'worker') and any(word in question for word in ('待接', '派单', '接单', '无人接', '超时')):
        return 'dispatch'
    if role == 'admin' and any(word in question for word in ('办理记录', '经办', '署名')):
        return 'activity'
    if role == 'worker' and '考勤' in question:
        return 'attendance'
    if any(word in question for word in ('预约', '工单', '任务', '服务', '排班', '上门')):
        return 'orders'
    return previous if previous in ('orders', 'dispatch', 'complaints', 'attendance', 'activity') else 'orders'


def order_filter(question):
    params = {}
    today = datetime.now(LOCAL_TIME).date()
    for word, days in (('今天', 0), ('明天', 1), ('后天', 2), ('昨天', -1)):
        if word in question:
            day = (today + timedelta(days=days)).isoformat()
            params.update(start_date=[day], end_date=[day])
            break
    if any(word in question for word in ('已完成', '历史', '结束的', '已结单')):
        params['bucket'] = ['history']
    elif any(word in question for word in ('办理中', '接下来', '未完成', '下一次')):
        params['bucket'] = ['active']
    return params


def local_model_advice(role, kind, metrics, fallback):
    """Send only fixed labels and counts to a model intentionally configured on this host."""
    model = os.getenv('ELDERCARE_OLLAMA_MODEL', '').strip()
    if not model:
        return fallback, '服务台建议'
    prompt = {'role': role, 'topic': kind, 'counts': metrics}
    request = Request('http://127.0.0.1:11434/api/chat', method='POST',
                      headers={'Content-Type': 'application/json'}, data=json.dumps({
                          'model': model, 'stream': False, 'options': {'num_predict': 140},
                          'messages': [
                              {'role': 'system', 'content': '你是居家养老服务台助手。依据角色、主题和统计给出两条简短中文办事建议。不诊断、不提供用药或诊疗建议、不编造记录、不声称替用户办理。'},
                              {'role': 'user', 'content': json.dumps(prompt, ensure_ascii=False)},
                          ],
                      }).encode())
    try:
        with urlopen(request, timeout=8) as response:
            text = json.load(response)['message']['content'].strip()
            if text:
                return text[:700], '本地模型建议'
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    return fallback, '服务台建议'


def response(role, kind, question, records, total, label, action):
    if records:
        reply = f'在当前账号可查看的范围内，找到 {total} 条{label}。下面列出最近 {len(records)} 条。'
    else:
        reply = f'在当前账号可查看的范围内，没有找到符合条件的{label}。你可以换个日期或查看原列表。'
    if kind == 'dispatch':
        fallback = '先核对服务时间和时段冲突。' + (
            '人工派单队列按预约时间从近到远排列；若预约时间已过，先协调改约。' if role == 'admin'
            else '确认有空、符合服务要求后，再从工作群接单。')
    elif kind == 'complaints':
        fallback = '打开保密投诉可以追踪处理进度。补充说明时写明发生的时间、服务单号和希望社区协助的事项。'
    elif kind == 'attendance':
        fallback = '如考勤状态与实际不符，请在沟通中心联系管理员核对。'
    elif kind == 'activity':
        fallback = '打开我的办理记录可以核对经办时间。轮班交接时，优先交代仍需跟进的事务。'
    elif role == 'worker':
        fallback = '按服务时间安排上门顺序，预留路程和核验时间；有冲突时尽早联系社区调度。'
    elif role == 'admin':
        fallback = '先看预约时间最近的在办工单，再核对待派、待确认和未履约记录。'
    else:
        fallback = '上门前核对预约时间和服务人员，用服务台的来访码完成核验；如需改期，请尽早联系社区。'
    advice, source = local_model_advice(role, kind, {'total': total, 'shown': len(records)}, fallback)
    return {'answer': reply, 'advice': advice, 'advice_source': source, 'records': records,
            'action': action, 'intent': kind}
