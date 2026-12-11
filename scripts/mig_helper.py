#!/usr/bin/python3 -I
"""Root-owned, isolated MIG helper. JSON stdin only; no shell or arbitrary commands."""
import fcntl
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

SMI = '/usr/bin/nvidia-smi'
POLICY = Path('/etc/gpu-harbor/mig-policy.json')
UUID = re.compile(r'GPU-[0-9a-fA-F-]{36}')


class Refused(ValueError):
    pass


def command(*args, allowed=(0,), timeout=30):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                       env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C'}, cwd='/')
    if p.returncode not in allowed:
        raise Refused('驱动/设备检查失败；未自动重试，请检查目标卡状态')
    return p.stdout


def policy():
    if not POLICY.exists():
        return {'gpus': {}}
    st = POLICY.stat()
    if POLICY.is_symlink() or st.st_uid != 0 or st.st_mode & 0o022:
        raise Refused('MIG 策略必须由 root 持有且不可由其他用户写入')
    return json.loads(POLICY.read_text())


def parse_profiles(text, placements):
    positions = {}
    for line in placements.splitlines():
        m = re.search(r'Profile ID\s+(\d+)\s+Placements?\s*:\s*\{([\d, ]+)\}:(\d+)', line)
        if m:
            positions[int(m[1])] = {'starts': [int(x) for x in m[2].split(',')], 'size': int(m[3])}
    profiles = []
    for line in text.splitlines():
        m = re.match(r'\|\s*\d+\s+MIG\s+(\S+)\s+(\d+)\s+\d+/(\d+)\s+([\d.]+)', line)
        if m and re.fullmatch(r'\d+g\.\d+gb', m[1]) and int(m[2]) in positions:
            profiles.append({'name': m[1], 'id': int(m[2]), 'max_instances': int(m[3]),
                             'memory_gib': float(m[4]), **positions[int(m[2])]})
    return profiles


def inventory():
    document = ET.fromstring(command(SMI, '-q', '-x'))
    listing = command(SMI, '-L')
    migs, parent = {}, None
    for line in listing.splitlines():
        if line.startswith('GPU '):
            m = re.search(r'UUID: (GPU-[^)]+)', line)
            parent = m[1] if m else None
        elif parent and 'MIG ' in line:
            m = re.search(r'MIG (\S+)\s+Device\s+(\d+): \(UUID: ([^)]+)', line)
            if m:
                migs.setdefault(parent, []).append({'profile': m[1], 'uuid': m[3]})
    cards = []
    for i, node in enumerate(document.findall('gpu')):
        uuid = node.findtext('uuid')
        if not uuid or not UUID.fullmatch(uuid):
            raise Refused('无法确认物理 GPU UUID')
        mode = node.findtext('mig_mode/current_mig', 'N/A')
        supported = mode in ['Enabled', 'Disabled']
        profiles = []
        if supported:
            profiles = parse_profiles(command(SMI, 'mig', '-i', uuid, '-lgip'), command(SMI, 'mig', '-i', uuid, '-lgipp'))
        processes = [{'pid': p.findtext('pid'), 'type': p.findtext('type')} for p in node.findall('.//process_info')]
        def memory(path):
            value = node.findtext(path, '')
            m = re.match(r'[\d.]+', value)
            return float(m[0]) if m else None
        cards.append({'uuid': uuid, 'index': i, 'name': node.findtext('product_name'),
                      'memory_total_mib': memory('fb_memory_usage/total'),
                      'memory_used_mib': memory('fb_memory_usage/used'),
                      'minor': node.findtext('minor_number'), 'mode': mode,
                      'pending_mode': node.findtext('mig_mode/pending_mig', 'N/A'),
                      'display_active': node.findtext('display_active'), 'processes': processes,
                      'profiles': profiles, 'migs': migs.get(uuid, []), 'supported': supported})
    return cards


def arrange(ids, profiles):
    if not ids or len(ids) > 16 or any(type(x) is not int for x in ids):
        raise Refused('请选择 1～16 个有效 MIG 规格')
    by_id = {p['id']: p for p in profiles}
    if any(x not in by_id or ids.count(x) > by_id[x]['max_instances'] for x in ids):
        raise Refused('规格不存在，或超过该规格最大实例数')

    def place(index, occupied):
        if index == len(ids):
            return []
        p = by_id[ids[index]]
        for start in p['starts']:
            slots = set(range(start, start + p['size']))
            if not occupied & slots:
                tail = place(index + 1, occupied | slots)
                if tail is not None:
                    return [{'id': p['id'], 'name': p['name'], 'start': start, 'size': p['size']}] + tail
        return None
    result = place(0, set())
    if result is None:
        raise Refused('所选规格无法在同一张卡上放置；不能跨卡合并 MIG')
    return result


def is_current_layout(card, mode, ids):
    if card.get('mode') != card.get('pending_mode'):
        return False
    if mode == 'full':
        return card.get('mode') == 'Disabled'
    if mode == 'clear':
        return card.get('mode') == 'Enabled' and not card.get('migs')
    by_id = {p['id']: p['name'] for p in card.get('profiles', [])}
    return (mode == 'partition' and bool(ids) and card.get('mode') == 'Enabled'
            and all(i in by_id for i in ids)
            and sorted(by_id[i] for i in ids) == sorted(m.get('profile', '') for m in card.get('migs', [])))


def holders(card):
    minor = card['minor']
    if not re.fullmatch(r'\d+', minor or ''):
        raise Refused('无法识别目标 GPU 设备节点')
    devices = [f'/dev/nvidia{minor}']
    for name in glob.glob(f'/proc/driver/nvidia/capabilities/gpu{minor}/mig/**/access', recursive=True):
        m = re.search(r'DeviceFileMinor:\s*(\d+)', Path(name).read_text())
        if m:
            devices.append('/dev/nvidia-caps/nvidia-cap' + m[1])
    if not all(Path(p).exists() for p in devices):
        raise Refused('目标 GPU 的设备节点不完整')
    output = command('/usr/bin/fuser', *devices, allowed=(0, 1), timeout=10)
    return sorted(set(re.findall(r'\d+', output)))


def describe(card, config):
    p = config.get('gpus', {}).get(card['uuid'], {})
    reasons = []
    if not card['supported']:
        reasons.append('此卡不支持 MIG 或驱动未提供 MIG 能力')
    if not p.get('allow_changes', False):
        reasons.append('服务器策略未授权修改此卡（NIM 专用卡可保持保护）')
    if not p.get('maintenance', False):
        reasons.append('未进入维护窗口；须先停止目标卡任务及相关 GPU 管理器')
    if card['display_active'] == 'Enabled' or card['processes']:
        reasons.append('GPU 正被计算或显示进程使用')
    if card['mode'] != card['pending_mode']:
        reasons.append('MIG 模式存在待生效变更；请先处理驱动或重启要求')
    device_holders = None
    if card['supported']:
        try:
            device_holders = []
            for pid in holders(card):
                proc = Path('/proc') / pid
                try:
                    name = (proc / 'comm').read_text().strip()[:80]
                    group = (proc / 'cgroup').read_text()
                    unit = re.search(r'/([^/\n]+\.service)(?:/|$)', group)
                    device_holders.append({'pid': pid, 'name': unit[1] if unit else name})
                except FileNotFoundError:
                    continue  # process exited during the read-only sample
        except (Refused, OSError):
            device_holders = None
    return {**card, 'policy': {'allow_changes': bool(p.get('allow_changes')), 'maintenance': bool(p.get('maintenance'))},
            'device_holders': device_holders, 'blocked_reasons': reasons}


def fingerprint(card, config):
    return hashlib.sha256(json.dumps({'card': card, 'policy': config}, sort_keys=True).encode()).hexdigest()


def prepare(request):
    uuid = request.get('gpu_uuid', '')
    if not isinstance(uuid, str) or not UUID.fullmatch(uuid):
        raise Refused('物理 GPU UUID 无效')
    mode = request.get('mode')
    if mode not in ['partition', 'clear', 'full']:
        raise Refused('操作必须是切割、释放分区或恢复整卡')
    config = policy()
    card = next((x for x in inventory() if x['uuid'] == uuid), None)
    if card is None:
        raise Refused('目标 GPU 已不存在')
    if is_current_layout(card, mode, request.get('profiles', [])):
        raise Refused('当前已是目标模式和布局，无需变更')
    reasons = describe(card, config)['blocked_reasons']
    if reasons:
        raise Refused('；'.join(reasons))
    pids = holders(card)
    if pids:
        raise Refused('目标 GPU 仍有设备句柄，请先人工释放；不会自动停止进程')
    profiles = request.get('profiles', [])
    if mode == 'clear' and card['mode'] != 'Enabled':
        raise Refused('当前已是整卡模式，没有 MIG 分区需要释放')
    if mode != 'partition' and profiles:
        raise Refused('释放分区和恢复整卡不能携带切割规格')
    layout = arrange(profiles, card['profiles']) if mode == 'partition' else []
    return {'gpu_uuid': uuid, 'gpu_name': card['name'], 'mode': mode, 'profiles': profiles,
            'layout': layout, 'before': card, 'fingerprint': fingerprint(card, config),
            'impact': '该卡现有 MIG 实例将全部销毁，重建后 UUID 改变。不会停止进程、修改其他卡或自动重启；失败时可能留下部分完成的布局。'}


def apply(request):
    plan = prepare(request)
    if request.get('fingerprint') != plan['fingerprint']:
        raise Refused('GPU 布局或策略已变化，请重新预览')
    uuid, mode = plan['gpu_uuid'], plan['mode']
    steps = []
    try:
        if plan['before']['mode'] == 'Enabled':
            command(SMI, 'mig', '-i', uuid, '-dci'); steps.append('destroy_compute_instances')
            command(SMI, 'mig', '-i', uuid, '-dgi'); steps.append('destroy_gpu_instances')
        if mode == 'full':
            command(SMI, '-i', uuid, '-mig', '0'); steps.append('disable_mig')
        else:
            if plan['before']['mode'] != 'Enabled':
                command(SMI, '-i', uuid, '-mig', '1'); steps.append('enable_mig')
                current = next(x for x in inventory() if x['uuid'] == uuid)
                if current['mode'] != 'Enabled' or current['pending_mode'] != 'Enabled':
                    raise Refused('启用 MIG 尚未生效，可能需要 GPU reset 或重启；不会自动执行')
            if mode == 'partition':
                spec = ','.join(f"{x['id']}:{x['start']}" for x in plan['layout'])
                command(SMI, 'mig', '-i', uuid, '-cgi', spec, '-C', timeout=90); steps.append('create_instances')
        after = next(x for x in inventory() if x['uuid'] == uuid)
        target_mode = 'Disabled' if mode == 'full' else 'Enabled'
        expected_count = len(plan['layout']) if mode == 'partition' else 0
        if after['mode'] != target_mode or after['pending_mode'] != target_mode or len(after['migs']) != expected_count:
            raise Refused('最终设备状态未达到预期，可能需要驱动维护；不会自动重启或回滚')
        return {'ok': True, 'steps': steps, 'gpu': after}
    except (Refused, subprocess.TimeoutExpired) as exc:
        return {'ok': False, 'steps': steps, 'error': str(exc) if isinstance(exc, Refused) else '驱动操作超时；请核查实际状态，勿重复提交', 'needs_inspection': True}


def main():
    if len(sys.argv) != 1:
        raise Refused('不接受命令行参数')
    raw = sys.stdin.buffer.read(16385)
    if len(raw) > 16384:
        raise Refused('请求过大')
    request = json.loads(raw)
    if not isinstance(request, dict):
        raise Refused('请求格式错误')
    action = request.get('action')
    if action == 'status':
        config = policy()
        print(json.dumps({'gpus': [describe(x, config) for x in inventory()]})); return
    if action not in ['plan', 'apply']:
        raise Refused('不支持的操作')
    fd = os.open('/run/lock/gpu-harbor-mig.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps(prepare(request) if action == 'plan' else apply(request)))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        message = str(exc) if isinstance(exc, Refused) else 'MIG 检查失败或有其他操作进行中，请核查服务器状态'
        print(json.dumps({'error': message})); sys.exit(1)
