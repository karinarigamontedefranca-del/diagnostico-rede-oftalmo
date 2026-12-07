#!/usr/bin/env python3
"""Gera public/bpmn/*.bpmn e public/data/*.json a partir dos arquivos originais em /source.
Nada é digitado à mão: todos os números vêm da planilha e todos os fluxos dos .bpm (Bizagi)."""
import zipfile, io, json, re, statistics, datetime, os, sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'source'); OUT_B = os.path.join(ROOT, 'public/bpmn'); OUT_D = os.path.join(ROOT, 'public/data')
os.makedirs(OUT_B, exist_ok=True); os.makedirs(OUT_D, exist_ok=True)
NS = '{http://www.wfmc.org/2009/XPDL2.2}'
Q = lambda t: NS + t
clean = lambda s: re.sub(r'\s+', ' ', (s or '').replace('\xa0', ' ')).strip()

# ---------------------------------------------------------------- BPMN
PROCS = [
  dict(id='glaucoma', file='Glaucoma.bpmn', title='Glaucoma', short='Jornada do paciente com glaucoma'),
  dict(id='exame-de-cornea', file='Cornea.bpmn', title='Exame de córnea', short='Exame de córnea (paciente nova)'),
  dict(id='retina', file='Retina.bpmn', title='Retina', short='Consulta, exames e procedimentos na retina (2º andar)'),
  dict(id='teste-de-lente', file='Diagrama_Teste_de_lente.bpmn', title='Teste de lente', short='Consulta de teste de lente'),
]

def read_diagram(path):
    """devolve o Diagram.xml (XPDL) que contém um processo com atividades"""
    outer = zipfile.ZipFile(path)
    best = None
    for n in outer.namelist():
        if not n.endswith('.diag'): continue
        inner = zipfile.ZipFile(io.BytesIO(outer.read(n)))
        root = ET.fromstring(inner.read('Diagram.xml'))
        n_act = len(list(root.iter(Q('Activity'))))
        if best is None or n_act > best[0]: best = (n_act, root)
    return best[1]

def argb(v):
    v = int(v) & 0xFFFFFFFF
    return '#%02x%02x%02x' % ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def via_map(nodes, flows):
    """rótulo (Sim/Não…) do fluxo que sai de uma decisão e chega ao nó"""
    kinds = {n['id']: n['kind'] for n in nodes}; v = {}
    for f in flows:
        if kinds.get(f['src']) == 'exclusiveGateway' and f['name']: v[f['dst']] = f['name']
    return v


def seq_map(nodes, flows):
    """ordem causal do percurso: ordenação topológica pelos fluxos (laços de volta ignorados), desempate pela posição x no desenho"""
    import heapq
    byid = {n['id']: n for n in nodes}; succ = {n['id']: [] for n in nodes}
    for f in flows: succ[f['src']].append(f['dst'])
    back = set(); state = {}
    def dfs(u):
        state[u] = 1
        for v in succ[u]:
            if state.get(v) == 1: back.add((u, v))
            elif v not in state: dfs(v)
        state[u] = 2
    for n in sorted(nodes, key=lambda n: n['x']):
        if n['kind'] == 'startEvent' and n['id'] not in state: dfs(n['id'])
    for n in nodes:
        if n['id'] not in state: dfs(n['id'])
    indeg = {n['id']: 0 for n in nodes}
    for f in flows:
        if (f['src'], f['dst']) not in back: indeg[f['dst']] += 1
    heap = [(byid[i]['x'], byid[i]['y'], i) for i, d in indeg.items() if d == 0]; heapq.heapify(heap); order = {}
    while heap:
        _, _, u = heapq.heappop(heap); order[u] = len(order)
        for v in succ[u]:
            if (u, v) in back: continue
            indeg[v] -= 1
            if indeg[v] == 0: heapq.heappush(heap, (byid[v]['x'], byid[v]['y'], v))
    return order

def node_out(n, via, seq):
    return dict(id=n['id'], name=n['name'], kind=n['kind'], lane=n['lane'], doc=n['doc'], gw=n['gw'], x=round(n['x']), y=round(n['y']), via=via.get(n['id']), seq=seq.get(n['id']))

def convert(proc):
    root = read_diagram(os.path.join(SRC, proc['file']))
    # pool real = a que tem lanes ou atividades
    wp = [w for w in root.iter(Q('WorkflowProcess')) if list(w.iter(Q('Activity')))][0]
    pool = [p for p in root.find(Q('Pools')) if p.get('Process') == wp.get('Id')][0]
    pg = pool.find(Q('NodeGraphicsInfos'))[0]; pc = pg.find(Q('Coordinates'))
    px, py, pw, ph = float(pc.get('XCoordinate')), float(pc.get('YCoordinate')), float(pg.get('Width')), float(pg.get('Height'))
    lanes = []
    for l in pool.find(Q('Lanes')):
        g = l.find('.//' + Q('NodeGraphicsInfo')); c = g.find(Q('Coordinates'))
        lanes.append(dict(id='Lane_' + l.get('Id')[:8], name=clean(l.get('Name')),
                          x=px + float(c.get('XCoordinate')), y=py + float(c.get('YCoordinate')),
                          w=float(g.get('Width')), h=float(g.get('Height'))))
    nodes = []
    for a in wp.iter(Q('Activity')):
        g = a.find('.//' + Q('NodeGraphicsInfo')); c = g.find(Q('Coordinates'))
        x, y, w, h = float(c.get('XCoordinate')), float(c.get('YCoordinate')), float(g.get('Width')), float(g.get('Height'))
        ev, rt = a.find(Q('Event')), a.find(Q('Route'))
        if ev is not None:
            kind = 'startEvent' if ev.find(Q('StartEvent')) is not None else 'endEvent'
        elif rt is not None:
            kind = 'exclusiveGateway'
        else:
            kind = 'task'
        doc = a.find(Q('Documentation'))
        nodes.append(dict(id='Node_' + a.get('Id')[:8], guid=a.get('Id'), name=clean(a.get('Name')), kind=kind,
                          x=x, y=y, w=w, h=h, doc=clean(doc.text) if doc is not None and doc.text else '',
                          gw=(rt.get('GatewayDirection') if rt is not None else None)))
    for n in nodes:
        cy = n['y'] + n['h'] / 2
        n['lane'] = next((l['id'] for l in lanes if l['y'] <= cy <= l['y'] + l['h']), None)
    flows = []
    for t in wp.iter(Q('Transition')):
        cg = t.find('.//' + Q('ConnectorGraphicsInfo'))
        pts = [(float(c.get('XCoordinate')), float(c.get('YCoordinate'))) for c in cg.iter(Q('Coordinates'))]
        flows.append(dict(id='Flow_' + t.get('Id')[:8], src='Node_' + t.get('From')[:8], dst='Node_' + t.get('To')[:8],
                          name=clean(t.get('Name')), pts=pts))
    ids = {n['id'] for n in nodes}
    assert all(f['src'] in ids and f['dst'] in ids for f in flows), 'transição aponta para nó inexistente'
    inc = {n['id']: [] for n in nodes}; out = {n['id']: [] for n in nodes}
    for f in flows: out[f['src']].append(f['id']); inc[f['dst']].append(f['id'])
    pool_name = clean(pool.get('Name'))
    P = []
    P.append('<?xml version="1.0" encoding="UTF-8"?>')
    P.append('<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Defs_%s" targetNamespace="http://skema.jr/rede-oftalmo">' % proc['id'])
    P.append('<bpmn:collaboration id="Collab_1"><bpmn:participant id="Pool_1" name=%s processRef="Process_1" /></bpmn:collaboration>' % quoteattr(pool_name))
    P.append('<bpmn:process id="Process_1" isExecutable="false">')
    if lanes:
        P.append('<bpmn:laneSet id="LaneSet_1">')
        for l in lanes:
            P.append('<bpmn:lane id="%s" name=%s>' % (l['id'], quoteattr(l['name'])))
            for n in nodes:
                if n['lane'] == l['id']: P.append('<bpmn:flowNodeRef>%s</bpmn:flowNodeRef>' % n['id'])
            P.append('</bpmn:lane>')
        P.append('</bpmn:laneSet>')
    for n in nodes:
        nm = (' name=%s' % quoteattr(n['name'])) if n['name'] else ''
        P.append('<bpmn:%s id="%s"%s>' % (n['xk'], n['id'], nm))
        if n['doc']: P.append('<bpmn:documentation>%s</bpmn:documentation>' % escape(n['doc']))
        for i in inc[n['id']]: P.append('<bpmn:incoming>%s</bpmn:incoming>' % i)
        for o in out[n['id']]: P.append('<bpmn:outgoing>%s</bpmn:outgoing>' % o)
        P.append('</bpmn:%s>' % n['xk'])
    for f in flows:
        nm = (' name=%s' % quoteattr(f['name'])) if f['name'] else ''
        P.append('<bpmn:sequenceFlow id="%s" sourceRef="%s" targetRef="%s"%s />' % (f['id'], f['src'], f['dst'], nm))
    P.append('</bpmn:process>')
    P.append('<bpmndi:BPMNDiagram id="Diagram_1"><bpmndi:BPMNPlane id="Plane_1" bpmnElement="Collab_1">')
    P.append('<bpmndi:BPMNShape id="Pool_1_di" bpmnElement="Pool_1" isHorizontal="true"><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNShape>' % (px, py, pw, ph))
    for l in lanes:
        P.append('<bpmndi:BPMNShape id="%s_di" bpmnElement="%s" isHorizontal="true"><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNShape>' % (l['id'], l['id'], l['x'], l['y'], l['w'], l['h']))
    for n in nodes:
        mk = ' isMarkerVisible="true"' if n['kind'] == 'exclusiveGateway' else ''
        P.append('<bpmndi:BPMNShape id="%s_di" bpmnElement="%s"%s><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNShape>' % (n['id'], n['id'], mk, n['x'], n['y'], n['w'], n['h']))
    for f in flows:
        P.append('<bpmndi:BPMNEdge id="%s_di" bpmnElement="%s">' % (f['id'], f['id']))
        for (x, y) in f['pts']: P.append('<di:waypoint x="%g" y="%g" />' % (x, y))
        P.append('</bpmndi:BPMNEdge>')
    P.append('</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>')
    with open(os.path.join(OUT_B, proc['id'] + '.bpmn'), 'w', encoding='utf-8') as fh: fh.write('\n'.join(P))
    return dict(id=proc['id'], title=proc['title'], short=proc['short'], poolName=pool_name, sourceFile=proc['file'],
                bpmn='bpmn/%s.bpmn' % proc['id'],
                lanes=[dict(id=l['id'], name=l['name']) for l in lanes],
                nodes=[node_out(n, via_map(nodes, flows), seq_map(nodes, flows)) for n in nodes],
                flows=[dict(id=f['id'], src=f['src'], dst=f['dst'], name=f['name']) for f in flows],
                counts=dict(tasks=sum(n['kind'] == 'task' for n in nodes), gateways=sum(n['kind'] == 'exclusiveGateway' for n in nodes),
                            events=sum(n['kind'].endswith('Event') for n in nodes), flows=len(flows), lanes=len(lanes)))


# ---- importador de BPMN 2.0 (export do Bizagi) -> BPMN limpo para o bpmn-js
BM = '{http://www.omg.org/spec/BPMN/20100524/MODEL}'
BD = '{http://www.omg.org/spec/BPMN/20100524/DI}'
DC = '{http://www.omg.org/spec/DD/20100524/DC}'
DI_ = '{http://www.omg.org/spec/DD/20100524/DI}'

def convert_bpmn(proc):
    root = ET.parse(os.path.join(SRC, proc['file'])).getroot()
    coll = root.find(BM + 'collaboration')
    _procs = {x.get('id'): x for x in root.findall(BM + 'process')}
    part = next(p for p in coll.findall(BM + 'participant') if p.get('name') and any(True for _ in _procs[p.get('processRef')].iter(BM + 'lane')))   # a outra participante é vazia
    pr = next(p for p in root.findall(BM + 'process') if p.get('id') == part.get('processRef'))
    pool_id, pool_name = part.get('id'), clean(part.get('name'))
    shapes = {}; edges = {}
    for sh in root.iter(BD + 'BPMNShape'):
        b = sh.find(DC + 'Bounds'); lb = sh.find(BD + 'BPMNLabel')
        lbb = lb.find(DC + 'Bounds') if lb is not None else None
        shapes[sh.get('bpmnElement')] = dict(x=float(b.get('x')), y=float(b.get('y')), w=float(b.get('width')), h=float(b.get('height')),
            label=(tuple(float(lbb.get(k)) for k in ('x', 'y', 'width', 'height')) if lbb is not None and float(lbb.get('width')) > 0 else None))
    for ed in root.iter(BD + 'BPMNEdge'):
        edges[ed.get('bpmnElement')] = [(float(w.get('x')), float(w.get('y'))) for w in ed.findall(DI_ + 'waypoint')]
    lanes = []
    for l in pr.iter(BM + 'lane'):
        g = shapes[l.get('id')]
        lanes.append(dict(id=l.get('id'), name=clean(l.get('name')), **g, refs=[r.text for r in l.findall(BM + 'flowNodeRef')]))
    KINDS = ('startEvent', 'endEvent', 'task', 'exclusiveGateway', 'inclusiveGateway')
    nodes = []
    for e in pr:
        k = e.tag.replace(BM, '')
        if k not in KINDS: continue
        g = shapes[e.get('id')]
        doc = e.find(BM + 'documentation')
        n = dict(id=e.get('id'), name=clean(e.get('name')), kind='exclusiveGateway' if k == 'inclusiveGateway' else k, xk=k, doc=clean(doc.text) if doc is not None and doc.text else '', gw=None, **g)
        cy = g['y'] + g['h'] / 2
        n['lane'] = next((l['id'] for l in lanes if n['id'] in l['refs']), None) or \
                    next((l['id'] for l in lanes if l['y'] <= cy <= l['y'] + l['h']), None)
        nodes.append(n)
    flows = [dict(id=f.get('id'), src=f.get('sourceRef'), dst=f.get('targetRef'), name=clean(f.get('name')), pts=edges[f.get('id')])
             for f in pr.findall(BM + 'sequenceFlow')]
    ids = {n['id'] for n in nodes}
    assert all(f['src'] in ids and f['dst'] in ids for f in flows), 'fluxo aponta para nó inexistente'
    notes = []
    for t in pr.findall(BM + 'textAnnotation'):
        tx = t.find(BM + 'text')
        notes.append(dict(id=t.get('id'), text=clean(tx.text if tx is not None else ''), **shapes[t.get('id')]))
    assocs = [dict(id=a.get('id'), src=a.get('sourceRef'), dst=a.get('targetRef'), pts=edges.get(a.get('id'), [])) for a in pr.findall(BM + 'association')]
    inc = {n['id']: [] for n in nodes}; out = {n['id']: [] for n in nodes}
    for f in flows: out[f['src']].append(f['id']); inc[f['dst']].append(f['id'])
    P = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Defs_%s" targetNamespace="http://skema.jr/rede-oftalmo">' % proc['id'],
         '<bpmn:collaboration id="Collab_1"><bpmn:participant id="Pool_1" name=%s processRef="Process_1" /></bpmn:collaboration>' % quoteattr(pool_name),
         '<bpmn:process id="Process_1" isExecutable="false"><bpmn:laneSet id="LaneSet_1">']
    for l in lanes:
        P.append('<bpmn:lane id="%s" name=%s>' % (l['id'], quoteattr(l['name'])))
        for n in nodes:
            if n['lane'] == l['id']: P.append('<bpmn:flowNodeRef>%s</bpmn:flowNodeRef>' % n['id'])
        P.append('</bpmn:lane>')
    P.append('</bpmn:laneSet>')
    for n in nodes:
        nm = (' name=%s' % quoteattr(n['name'])) if n['name'] else ''
        P.append('<bpmn:%s id="%s"%s>' % (n['kind'], n['id'], nm))
        if n['doc']: P.append('<bpmn:documentation>%s</bpmn:documentation>' % escape(n['doc']))
        for i in inc[n['id']]: P.append('<bpmn:incoming>%s</bpmn:incoming>' % i)
        for o in out[n['id']]: P.append('<bpmn:outgoing>%s</bpmn:outgoing>' % o)
        P.append('</bpmn:%s>' % n['kind'])
    for f in flows:
        nm = (' name=%s' % quoteattr(f['name'])) if f['name'] else ''
        P.append('<bpmn:sequenceFlow id="%s" sourceRef="%s" targetRef="%s"%s />' % (f['id'], f['src'], f['dst'], nm))
    for t in notes: P.append('<bpmn:textAnnotation id="%s"><bpmn:text>%s</bpmn:text></bpmn:textAnnotation>' % (t['id'], escape(t['text'])))
    for a in assocs: P.append('<bpmn:association id="%s" sourceRef="%s" targetRef="%s" />' % (a['id'], a['src'], a['dst']))
    P.append('</bpmn:process>')
    P.append('<bpmndi:BPMNDiagram id="Diagram_1"><bpmndi:BPMNPlane id="Plane_1" bpmnElement="Collab_1">')
    g = dict(shapes[pool_id])
    band = min(l['x'] for l in lanes) - g['x']          # faixa do título do pool; o export do Bizagi deixa só 10 px
    if band < 40: g['x'] -= 40 - band; g['w'] += 40 - band
    P.append('<bpmndi:BPMNShape id="Pool_1_di" bpmnElement="Pool_1" isHorizontal="true"><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNShape>' % (g['x'], g['y'], g['w'], g['h']))
    for l in lanes:
        P.append('<bpmndi:BPMNShape id="%s_di" bpmnElement="%s" isHorizontal="true"><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNShape>' % (l['id'], l['id'], l['x'], l['y'], l['w'], l['h']))
    for n in list(nodes) + notes:
        mk = ' isMarkerVisible="true"' if n.get('kind') == 'exclusiveGateway' else ''
        lab = ('<bpmndi:BPMNLabel><dc:Bounds x="%g" y="%g" width="%g" height="%g" /></bpmndi:BPMNLabel>' % n['label']) if n.get('label') and n.get('kind') != 'task' else ''
        P.append('<bpmndi:BPMNShape id="%s_di" bpmnElement="%s"%s><dc:Bounds x="%g" y="%g" width="%g" height="%g" />%s</bpmndi:BPMNShape>' % (n['id'], n['id'], mk, n['x'], n['y'], n['w'], n['h'], lab))
    for f in list(flows) + assocs:
        P.append('<bpmndi:BPMNEdge id="%s_di" bpmnElement="%s">' % (f['id'], f['id']))
        for (x, y) in f['pts']: P.append('<di:waypoint x="%g" y="%g" />' % (x, y))
        P.append('</bpmndi:BPMNEdge>')
    P.append('</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>')
    with open(os.path.join(OUT_B, proc['id'] + '.bpmn'), 'w', encoding='utf-8') as fh: fh.write('\n'.join(P))
    return dict(id=proc['id'], title=proc['title'], short=proc['short'], poolName=pool_name, sourceFile=proc['file'],
                bpmn='bpmn/%s.bpmn' % proc['id'],
                lanes=[dict(id=l['id'], name=l['name']) for l in lanes],
                nodes=[node_out(n, via_map(nodes, flows), seq_map(nodes, flows)) for n in nodes],
                flows=[dict(id=f['id'], src=f['src'], dst=f['dst'], name=f['name']) for f in flows],
                notes=[dict(id=t['id'], text=t['text']) for t in notes],
                counts=dict(tasks=sum(n['kind'] == 'task' for n in nodes), gateways=sum(n['kind'] == 'exclusiveGateway' for n in nodes),
                            events=sum(n['kind'].endswith('Event') for n in nodes), flows=len(flows), lanes=len(lanes)))

def convert_any(p):
    return convert_bpmn(p) if p['file'].endswith('.bpmn') else convert(p)

procs = [convert_any(p) for p in PROCS]

# origem de cada etapa do fluxo de córnea: desenho original da equipe × acrescentada a partir da entrevista
_ORIG = {'Node_entender', 'Node_fenda', 'Node_grau', 'Node_grins', 'Node_relatorio', 'Node_entrega'}
for _p in procs:
    for _n in _p['nodes']:
        _n['origin'] = 'diagrama'

# ---------------------------------------------------------------- planilha
# Medicoes_Rede_Oftalmo.xlsx: aba "1ºandar" (dados a partir da linha 3) e aba "2ºandar".
# Os tempos digitados como "2:17" ficam guardados como horário 02:17 — na planilha significam 2 min 17 s
# (hora = minutos, minuto = segundos). Início/Fim, ao contrário, são horários do relógio.
wb = openpyxl.load_workbook(os.path.join(SRC, 'Medicoes_Rede_Oftalmo.xlsx'), data_only=True)
W1, W2 = wb['1ºandar'], wb['2ºandar']
FIRST = 3
def mmss(v):
    if isinstance(v, str) and re.fullmatch(r'\d{1,3}[:;.]\d{2}', v.strip()):   # digitado como texto: “25:09” = 25 min 9 s
        m, sec = re.split(r'[:;.]', v.strip()); return int(m) * 60 + int(sec)
    if isinstance(v, str) and re.fullmatch(r'\d{1,3}\s*min', v.strip(), re.I):   # “26 min”
        return int(re.match(r'\d+', v.strip()).group()) * 60
    return v.hour * 60 + v.minute if isinstance(v, datetime.time) else None
def tod(v):
    if isinstance(v, str) and re.fullmatch(r'\d{1,2}[;.]\d{2}', v.strip()):   # erro de digitação: “09;05” = 09:05
        h, m = re.split(r'[;.]', v.strip()); return int(h) * 3600 + int(m) * 60
    return v.hour * 3600 + v.minute * 60 + v.second if isinstance(v, datetime.time) else None
def hhmm(v):
    t = tod(v)
    return '%02d:%02d' % (t // 3600, t % 3600 // 60) if t is not None else None
def cell(ws, col, r): return ws['%s%d' % (col, r)].value
def rows_of(ws): return range(FIRST, ws.max_row + 1)

steps = []
def add_step(id_, label, phase, samples, excluded=None, **kw):
    vals = [s['seconds'] for s in samples]
    steps.append(dict(id=id_, label=label, phase=phase, n=len(vals),
              mean=round(statistics.mean(vals), 2) if vals else None,
              median=statistics.median(vals) if vals else None,
              min=min(vals) if vals else None, max=max(vals) if vals else None,
              stdev=round(statistics.stdev(vals), 2) if len(vals) > 1 else None,
              samples=samples, excluded=excluded or [], **kw))

def direct(ws, id_, label, phase, ncol, tcol, ocol=None, kind='cronometrado', **kw):
    smp, exc = [], []
    for r in rows_of(ws):
        v = cell(ws, tcol, r)
        if v in (None, ''): continue
        sx, note = mmss(v), None
        if sx is None and isinstance(v, datetime.timedelta):   # digitado como hh:mm:ss (ex.: 0:24:50) — vale 24 min 50 s
            sx, note = int(v.total_seconds()), 'Digitado em outro formato (0:24:50); lido como 24 min 50 s.'.replace('0:24:50', '%d:%02d' % divmod(int(v.total_seconds()), 60)).replace('24 min 50 s', '%d min %d s' % divmod(int(v.total_seconds()), 60))
        if sx is None: exc.append(dict(row=r, raw=str(v), reason='valor não é uma duração')); continue
        if sx >= 3 * 3600: exc.append(dict(row=r, raw=str(v), reason='duração implausível (≥ 3 h); provável erro de digitação')); continue
        obs = cell(ws, ocol, r) if ocol else None
        smp.append(dict(row=r, obs=cell(ws, ncol, r) if ncol else None, seconds=sx, note=clean(obs) if obs else note))
    add_step(id_, label, phase, smp, exc, source='Colunas %s%s' % (ncol + '–' if ncol else '', tcol), kind=kind, **kw)

def start_end(ws, id_, label, phase, a, b, d, obs_col='A'):
    smp, exc = [], []
    for r in rows_of(ws):
        sa, sb = cell(ws, a, r), cell(ws, b, r)
        ta, tb = tod(sa), tod(sb)
        if ta is None and tb is None: continue
        if ta is None or tb is None: exc.append(dict(row=r, raw='%s – %s' % (sa, sb), reason='início ou fim ausente')); continue
        if tb - ta < 0: exc.append(dict(row=r, raw='%s – %s' % (hhmm(sa), hhmm(sb)), reason='horário de fim anterior ao de início')); continue
        if tb == ta: exc.append(dict(row=r, raw='%s – %s' % (hhmm(sa), hhmm(sb)), reason='início e fim iguais (duração 0 s); não é uma medição válida')); continue
        smp.append(dict(row=r, obs=cell(ws, obs_col, r) if obs_col else None, seconds=tb - ta, start=hhmm(sa), end=hhmm(sb), note=None))
    add_step(id_, label, phase, smp, exc, source='Colunas %s–%s' % (a, d), kind='início / fim')

# --- 1º andar: tempos cronometrados direto (mm:ss)
for id_, label, phase, cn, ct, co in [
  ('atendimento-glaucoma', 'Recepção Glaucoma', 'Chegada', 'A', 'B', 'C'),
  ('microscopia', 'Microscopia', 'Exames', 'D', 'E', 'F'),
  ('topografia', 'Topografia', 'Exames', 'G', 'H', 'I'),
  ('tonometria-sopro', 'Tonometria de sopro', 'Exames', 'J', 'K', 'L'),
  ('auto-refratario', 'Auto refratário', 'Exames', 'M', 'N', 'O'),
  ('glaucoma-consulta', 'Glaucoma Consulta', 'Consulta', 'T', 'U', 'V'),
  ('cornea-consulta', 'Córnea Consulta', 'Consulta', 'W', 'X', 'Y')]:
    direct(W1, id_, label, phase, cn, ct, co)
# --- Recepção (Portaria): aba 2ºandar, colunas A (nº) e B (tempo)
direct(W2, 'recepcao', 'Recepção (Portaria)', 'Chegada', 'A', 'B')
# a Recepção vem antes das demais etapas na lista
steps.insert(0, steps.pop())

# --- Campo visual: início/fim; nas linhas sem horário ("x") vale a duração cronometrada (coluna AA)
smp, exc = [], []
for r in rows_of(W1):
    a, b, d = cell(W1, 'AF', r), cell(W1, 'AG', r), cell(W1, 'AH', r)
    ta, tb = tod(a), tod(b)
    if ta is not None and tb is not None:
        calc = tb - ta
        if calc < 0: exc.append(dict(row=r, raw='%s – %s' % (hhmm(a), hhmm(b)), reason='horário de fim anterior ao de início')); continue
        item = dict(row=r, obs=cell(W1, 'A', r), seconds=calc, start=hhmm(a), end=hhmm(b), note=None)
        if isinstance(d, datetime.time) and mmss(d) != calc:
            item['flag'] = 'conferir'; item['note'] = 'A duração escrita na planilha difere do intervalo início–fim; usado o intervalo registrado.'
        smp.append(item)
    elif a == 'x' and isinstance(d, datetime.time):
        smp.append(dict(row=r, obs=cell(W1, 'A', r), seconds=mmss(d), note='Tempo cronometrado direto (sem horário de início/fim)'))
add_step('campo-visual', 'Campo visual', 'Exames', smp, exc, source='Colunas AF–AH', kind='cronometrado / início-fim')

start_end(W1, 'pentacam', 'Pentacam', 'Exames', 'Q', 'R', 'S')
start_end(W1, 'oct', 'OCT', 'Exames', 'Z', 'AA', 'AB')
start_end(W1, 'paquimetria', 'Paquimetria corneana', 'Exames', 'AC', 'AD', 'AE')
start_end(W1, 'retinografia', 'Retinografia', 'Exames', 'AI', 'AJ', 'AK')

# --- Atendimento Córnea (antes "Pós-consulta"): tempo de atendimento (AH) + início/fim quando houver
smp, exc = [], []
for r in rows_of(W1):
    v = cell(W1, 'AN', r)
    if v in (None, ''): continue
    sx = mmss(v)
    if sx is None: exc.append(dict(row=r, raw=str(v), reason='valor não é uma duração')); continue
    a, b = cell(W1, 'AL', r), cell(W1, 'AM', r)
    item = dict(row=r, obs=cell(W1, 'A', r), seconds=sx, note=None)
    if tod(a) is not None and tod(b) is not None: item.update(start=hhmm(a), end=hhmm(b))
    smp.append(item)
add_step('atendimento-cornea', 'Recepção Córnea', 'Córnea', smp, exc, source='Colunas AL–AN', kind='cronometrado / início-fim')
# --- 2º andar: Retina
direct(W2, 'consultorio-retina', 'Consultório Retina', 'Retina', 'D', 'E', 'F')
direct(W2, 'atendimento-retina', 'Recepção Retina', 'Retina', 'G', 'H', None)
start_end(W2, 'oct-retina', 'OCT (Retina)', 'Retina', 'J', 'K', 'K', obs_col=None)
start_end(W2, 'biometria-retina', 'Biometria (Retina)', 'Retina', 'M', 'N', 'N', obs_col=None)
start_end(W2, 'opa-retina', 'OPD (Retina)', 'Retina', 'P', 'Q', 'Q', obs_col=None)
start_end(W2, 'angiografia-retina', 'Angiografia (Retina)', 'Retina', 'S', 'T', 'T', obs_col=None)
start_end(W2, 'retinografia-retina', 'Retinografia (Retina)', 'Retina', 'V', 'W', 'W', obs_col=None)
RETINA = {'consultorio-retina', 'atendimento-retina', 'oct-retina', 'biometria-retina', 'opa-retina', 'angiografia-retina', 'retinografia-retina'}
empty_steps = []

# ---------------------------------------------------------------- associação etapa-do-fluxograma ↔ medição
g = next(p for p in procs if p['id'] == 'glaucoma')
cor = next(p for p in procs if p['id'] == 'exame-de-cornea')
ret = next(p for p in procs if p['id'] == 'retina')
def mknode(proc):
    def node(name_part):
        hits = [n for n in proc['nodes'] if name_part.lower() in n['name'].lower() and n['kind'] == 'task']
        if len(hits) > 1: hits = [n for n in hits if n['name'].lower() == name_part.lower()] or hits
        assert len(hits) == 1, (proc['id'], name_part, hits)
        return hits[0]['id']
    return node
node, cnode, rnode = mknode(g), mknode(cor), mknode(ret)
lane = lambda proc, part: next(l['id'] for l in proc['lanes'] if part.lower() in l['name'].lower())
lane_exames, lane_medico_g, lane_tecnicas_cor = lane(g, 'Exames'), lane(g, 'Consultório'), lane(cor, 'Técnicas')
lane_medico_cor = lane(cor, 'Médico')
PRE = node('Realizar pré-exames')
OBRIG = node('exames obrigatórios')
LINK = {
  'recepcao': dict(process='glaucoma', nodes=[node('Portaria identifica'), node('Recepção recebe o paciente')], confidence='provável',
       note='A planilha mede “Recepção (Portaria)” como uma etapa única; no fluxograma ela corresponde às duas tarefas da entrada (Portaria e Recepção). O mesmo tempo é exibido nas duas, sem soma.'),
  'atendimento-glaucoma': dict(process='glaucoma', nodes=[node('Recepção abre ficha')], confidence='provável', note='“Recepção Glaucoma” é o tempo na recepção do 1º andar, associado à abertura da ficha.'),
  'auto-refratario': dict(process='glaucoma', nodes=[node('Refração')], confidence='provável', note='O auto refrator é o equipamento da etapa de refração.'),
  'microscopia': dict(process='glaucoma', nodes=[PRE], confidence='provável', note='A tarefa do fluxograma reúne os pré-exames (tonometria, autorrefração e microscopia); a planilha mede cada um separadamente.'),
  'tonometria-sopro': dict(process='glaucoma', nodes=[PRE], confidence='provável', note='A tarefa do fluxograma reúne os pré-exames (tonometria, autorrefração e microscopia); a planilha mede cada um separadamente.'),
  **{k: dict(process='glaucoma', nodes=[OBRIG], confidence='provável', note='Exame obrigatório do glaucoma; o fluxograma reúne todos na mesma tarefa e a planilha mede cada um separadamente.')
     for k in ('oct', 'paquimetria', 'campo-visual', 'retinografia')},
}
RETLINK = {
  'atendimento-retina': dict(process='retina', nodes=[rnode('Recepcionista chama a senha')], confidence='provável', note='“Recepção Retina” é o tempo na recepção, da chamada da senha à entrada do paciente.'),
  **{k: dict(process='retina', nodes=[rnode('Técnicas realizam os exames do pedido')], confidence='provável', note='Um dos exames do pedido feitos pelas técnicas.') for k in ('oct-retina', 'biometria-retina', 'opa-retina', 'angiografia-retina', 'retinografia-retina')},
  'consultorio-retina': dict(process='retina', nodes=[rnode('Médico atende')], confidence='provável', note=None),
}
CORLINK = {
  'atendimento-cornea': dict(process='exame-de-cornea', nodes=[cnode('Recepção faz a ficha')], confidence='provável', note='“Recepção Córnea” é o tempo da recepção do 1º andar para a córnea, associado à criação da ficha.'),
  'cornea-consulta': dict(process='exame-de-cornea', nodes=[], lane=lane_medico_cor, confidence='raia', note='A planilha mede a consulta da córnea como um bloco; no fluxograma ela corresponde à raia do médico. Associação por raia.'),
}
LANE_STEPS = {lane_exames: ['topografia', 'pentacam'], lane_medico_g: ['glaucoma-consulta']}
for st in steps:
    sid = st['id']
    st['group'] = 'retina' if sid in RETINA else 'principal'
    if sid in RETLINK: st['link'] = RETLINK[sid]
    elif sid in CORLINK: st['link'] = CORLINK[sid]
    elif sid in LINK: st['link'] = LINK[sid]
    elif sid in LANE_STEPS[lane_exames]:
        st['link'] = dict(process='glaucoma', nodes=[], lane=lane_exames, confidence='raia', note='O fluxograma não detalha este exame individualmente; a medição é associada à raia “Exames”.')
    elif sid in LANE_STEPS[lane_medico_g]:
        st['link'] = dict(process='glaucoma', nodes=[], lane=lane_medico_g, confidence='raia', note='A consulta é associada à raia “Consultório médico”.')
    else:
        st['link'] = dict(process='glaucoma', nodes=[], confidence='sem etapa equivalente', note='Não há tarefa com este nome no fluxograma; mantida apenas nos dados do processo.')
    st['process'] = st['link']['process']
    if st['kind'] == 'intervalo do posto':
        st['link'] = dict(process=st['link']['process'], nodes=[], confidence='sem etapa equivalente', note='Intervalo em que o posto ficou sem paciente; não é uma etapa da jornada.')

n_valid = sum(len(x['samples']) for x in steps if x['kind'] != 'intervalo do posto')
quality = [
 dict(id='fonte', level='info', title='Fonte dos dados', text='Medicoes_Rede_Oftalmo.xlsx (abas 1ºandar e 2ºandar). Tempos digitados como “2:17” foram lidos como 2 min 17 s.'),
 dict(id='independentes', level='info', title='Medições independentes por etapa', text='Cada etapa tem a sua própria contagem de pacientes; por isso o site não soma etapas nem calcula tempo total de permanência.'),
 dict(id='excluidos', level='corrigido', title='Valores desconsiderados', text='Valores que não são durações válidas (“x”, horários fora do formato) foram desconsiderados e estão listados em cada etapa. Nenhum valor válido foi alterado.'),
]

# ---------------------------------------------------------------- agenda de horários × cronoanálise (sem contar 2 vezes)
import math
ag_ws = openpyxl.load_workbook(os.path.join(SRC, 'Agenda_horarios.xlsx'), data_only=True)['Horários']
ag_rows = [r for r in ag_ws.iter_rows(min_row=2, values_only=True) if r[0]]
hm = lambda t: t.strftime('%H:%M') if hasattr(t, 'strftime') else None
AG_COLS = {'campo-visual': (4, 5), 'retinografia': (6, 7), 'paquimetria': (8, 9), 'oct': (10, 11)}
have = {(st['id'], x.get('start'), x.get('end')) for st in steps for x in st['samples'] if x.get('start')}
ag_total = ag_match = 0
for r in ag_rows:
    for sid, (a, b) in AG_COLS.items():
        if r[a] and r[b]:
            ag_total += 1; ag_match += (sid, hm(r[a]), hm(r[b])) in have
ag_dates = sorted({datetime.datetime.strptime(r[0], '%d/%m/%Y').date() for r in ag_rows})
print('agenda: %d pacientes, %d tempos de exame, %d já na cronoanálise' % (len(ag_rows), ag_total, ag_match))
quality.append(dict(id='agenda', level='info', title='Agenda de horários já está na cronoanálise',
    text='A planilha “agenda de horários” (%d pacientes em %s) traz Campo visual, Retinografia, Paquimetria e OCT. Dos %d tempos de exame dela, %d já constam na cronoanálise (mesmo início e fim) e não foram somados de novo: o site usa só a cronoanálise.' % (
        len(ag_rows), ' e '.join(d.strftime('%d/%m') for d in ag_dates), ag_total, ag_match)))

# ---------------------------------------------------------------- cronograma de coleta
PLAN_TARGET, PLAN_PER_VISIT, PLAN_PER_WEEK = 100, 35, 2
PLAN_EXCLUDED = ['oct', 'campo-visual', 'retinografia', 'paquimetria']
plan_steps = [st for st in steps if st['id'] not in PLAN_EXCLUDED and st['group'] == 'principal' and st['kind'] != 'intervalo do posto']
rows_ = [dict(id=st['id'], label=st['label'], n=st['n'], missing=max(0, PLAN_TARGET - st['n']),
              visits=math.ceil(max(0, PLAN_TARGET - st['n']) / PLAN_PER_VISIT)) for st in plan_steps]
n_visits = max([r['visits'] for r in rows_] + [0])
weekdays = sorted({d.weekday() for d in ag_dates})                  # dias da semana das visitas já feitas (qui/sex)
d = ag_dates[-1] + datetime.timedelta(days=1); visits_dates = []
while len(visits_dates) < n_visits:
    if d.weekday() in weekdays: visits_dates.append(d)
    d += datetime.timedelta(days=1)
def after(i, r): return min(PLAN_TARGET, r['n'] + PLAN_PER_VISIT * i)
visits_ = []
for i, dt in enumerate(visits_dates, 1):
    visits_.append(dict(n=i, date=dt.isoformat(), closes=[r['label'] for r in rows_ if r['visits'] == i],
                        lowest=min(after(i, r) for r in rows_)))
nxt = d
while nxt.weekday() not in weekdays: nxt += datetime.timedelta(days=1)
# início do calendário: próximo dia de coleta (qui/sex) depois da data em que o site é gerado
start = datetime.date.today() + datetime.timedelta(days=1)
while start.weekday() not in weekdays: start += datetime.timedelta(days=1)
plan = dict(target=PLAN_TARGET, perVisit=PLAN_PER_VISIT, perWeek=PLAN_PER_WEEK, excluded=[st['label'] for st in steps if st['id'] in PLAN_EXCLUDED],
            steps=rows_, visits=n_visits, schedule=visits_, lastDone=ag_dates[-1].isoformat(), end=visits_dates[-1].isoformat() if visits_dates else None, next=nxt.isoformat(),
            bottleneck=[r['label'] for r in rows_ if r['visits'] == n_visits],
            weekdays=weekdays, start=start.isoformat())
print('plano:', n_visits, 'visitas →', plan['end'], [r['label'] + ' ' + str(r['visits']) for r in rows_])

# ---------------------------------------------------------------- rótulos de tempo total dentro dos fluxogramas
for p in procs:
    p['totalLabel'] = None
    for n in p['nodes'] + [dict(name=t['text']) for t in p.get('notes', [])]:
        m = re.search(r'tempo total aprox\.?\s*([0-9]+:[0-9]{2})(.*)$', n['name'])
        if m: p['totalLabel'] = dict(value=m.group(1), note=clean(m.group(2)).strip(' ()'), text=n['name'])
        m2 = re.search(r'só da etapa de consulta.*aprox\.\s*([0-9]+:[0-9]{2})', n['name'])
        if m2: p['totalLabel'] = dict(value=m2.group(1), note='só a etapa de consulta', text=n['name'])

# ---------------------------------------------------------------- saída
json.dump(dict(processes=procs), open(os.path.join(OUT_D, 'processes.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(dict(source='Medicoes_Rede_Oftalmo.xlsx · abas “1ºandar” e “2ºandar”', unit='segundos', steps=steps,
               plan=plan, emptySteps=empty_steps, laneSteps={k: v for k, v in LANE_STEPS.items()}, quality=quality),
          open(os.path.join(OUT_D, 'measurements.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for s in steps: print('%-34s n=%-3d mean=%-8s med=%-6s min=%-5s max=%-6s exc=%d' % (s['label'], s['n'], s['mean'], s['median'], s['min'], s['max'], len(s['excluded'])))
for p in procs: print(p['id'], p['counts'], p['totalLabel'])
