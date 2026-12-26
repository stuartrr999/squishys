# Renders the game's backgrounds with Blender (pip install bpy). The camera matches the game's.
#   python render.py OUT_DIR SCALE_PERCENT SAMPLES scene [scene...]
# Each scene gives NAME.png (the view) and NAME-light.png (a 360 degree view, used to light the squishy).
import bpy, sys, math, random
from math import sin, cos, pi, tau, radians
from mathutils import Vector, noise, Matrix

OUT, SCALE, SPP, *NAMES = sys.argv[1:]
G = -.31  # ground height: the cushion's underside
R = random.Random(7)
FOG = H = None
data, col = bpy.data, None

# ---------- materials ----------
def rgb(h):
    if not isinstance(h, str): return (*h, 1)
    return (*[(lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5)], 1)

def P(color, rough=.6, noise2=None, bump=None, vary=0, glow=0, sss=0, coat=0, sheen=0, metal=0, glass=0, attr=False):
    """noise2=(colour, scale) mottles; bump=(scale, strength); vary=per-copy brightness; attr=use vertex colours"""
    m = data.materials.new('m'); m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n['Principled BSDF']; I = b.inputs
    I['Base Color'].default_value = rgb(color); I['Roughness'].default_value = rough; I['Metallic'].default_value = metal
    I['Subsurface Weight'].default_value = sss; I['Subsurface Radius'].default_value = (.3, .18, .12); I['Subsurface Scale'].default_value = .3
    I['Coat Weight'].default_value = coat; I['Coat Roughness'].default_value = .08; I['Sheen Weight'].default_value = sheen; I['Transmission Weight'].default_value = glass
    pos = n.new('ShaderNodeNewGeometry').outputs['Position'] if not vary else n.new('ShaderNodeTexCoord').outputs['Object']
    c = None
    if attr:
        a = n.new('ShaderNodeVertexColor'); a.layer_name = 'c'; c = a.outputs[0]
    if noise2:
        t = n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value = noise2[1]; t.inputs['Detail'].default_value = 6; l.new(pos, t.inputs['Vector'])
        r = n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].position = .38; r.color_ramp.elements[1].position = .64
        r.color_ramp.elements[0].color = rgb(color); r.color_ramp.elements[1].color = rgb(noise2[0]); l.new(t.outputs[0], r.inputs[0]); c = r.outputs[0]
    if vary:
        o = n.new('ShaderNodeObjectInfo'); h = n.new('ShaderNodeHueSaturation'); mr = n.new('ShaderNodeMapRange')
        mr.inputs[3].default_value = 1 - vary; mr.inputs[4].default_value = 1 + vary; l.new(o.outputs['Random'], mr.inputs[0]); l.new(mr.outputs[0], h.inputs['Value'])
        h.inputs['Color'].default_value = rgb(color)
        if c: l.new(c, h.inputs['Color'])
        c = h.outputs[0]
    if c: l.new(c, I['Base Color'])
    if glow:
        I['Emission Strength'].default_value = glow; I['Emission Color'].default_value = rgb(color)
        if c: l.new(c, I['Emission Color'])
    if bump:
        t = n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value = bump[0]; t.inputs['Detail'].default_value = 8; l.new(pos, t.inputs['Vector'])
        u = n.new('ShaderNodeBump'); u.inputs['Strength'].default_value = bump[1]; u.inputs['Distance'].default_value = .05; l.new(t.outputs[0], u.inputs['Height']); l.new(u.outputs[0], I['Normal'])
    if FOG and not glow:  # far things fade into the air
        fc, near, far, most = FOG
        cam = n.new('ShaderNodeCameraData'); mr = n.new('ShaderNodeMapRange'); mr.inputs[1].default_value = near; mr.inputs[2].default_value = far; mr.inputs[4].default_value = most
        e = n.new('ShaderNodeEmission'); e.inputs[0].default_value = rgb(fc); x = n.new('ShaderNodeMixShader'); out = n['Material Output']
        l.new(cam.outputs['View Distance'], mr.inputs[0]); l.new(mr.outputs[0], x.inputs[0]); l.new(b.outputs[0], x.inputs[1]); l.new(e.outputs[0], x.inputs[2]); l.new(x.outputs[0], out.inputs[0])
    return m

# ---------- meshes ----------
def mesh(vs, fs, mat, smooth=True, cols=None):
    me = data.meshes.new('o'); me.from_pydata(vs, [], fs); me.update()
    if smooth: me.shade_smooth()
    if cols:
        a = me.color_attributes.new('c', 'FLOAT_COLOR', 'POINT')
        for i, c in enumerate(cols): a.data[i].color = c
    me.materials.append(mat); return me

def put(me, at=(0, 0, 0), s=1, rot=(0, 0, 0), parent=None):
    o = data.objects.new('o', me); o.location = at; o.scale = s if hasattr(s, '__len__') else (s, s, s); o.rotation_euler = rot
    bpy.context.scene.collection.objects.link(o)
    if parent: o.parent = parent
    return o

def group(at=(0, 0, 0), s=1, rot=(0, 0, 0)): return put(None, at, s, rot)

def ball(mat, lump=0, freq=2, nu=48, nv=28, fn=None):
    vs, fs = [], []
    for j in range(nv + 1):
        for i in range(nu):
            a, b = i / nu * tau, j / nv * pi; v = Vector((sin(b) * cos(a), sin(b) * sin(a), cos(b)))
            if lump: v *= 1 + lump * noise.fractal(v * freq + Vector((mat.name.__hash__() % 50, 3, 1)), 1, 2, 4)
            if fn: v = fn(v, a, b)
            vs.append(v)
    for j in range(nv):
        for i in range(nu): k = (i + 1) % nu; fs.append((j * nu + i, (j + 1) * nu + i, (j + 1) * nu + k, j * nu + k))
    return mesh(vs, fs, mat)

def lathe(pts, mat, n=48, smooth=True):  # pts: (radius, height)
    vs = [(r * cos(i / n * tau), r * sin(i / n * tau), z) for r, z in pts for i in range(n)]
    fs = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(pts) - 1) for i in range(n)]
    return mesh(vs, fs, mat, smooth)

def tube(pts, rad, mat, n=12, cols=None):  # rad: number or function of 0..1
    pts = [Vector(p) for p in pts]; vs, fs, cs = [], [], []; m = len(pts); side = Vector((.13, .9, .21))
    for j, p in enumerate(pts):
        t = (pts[min(j + 1, m - 1)] - pts[max(j - 1, 0)]).normalized(); u = t.cross(side).normalized(); w = t.cross(u); r = rad(j / (m - 1)) if callable(rad) else rad
        for i in range(n):
            a = i / n * tau; vs.append(p + (u * cos(a) + w * sin(a)) * r)
            if cols: cs.append(cols(j / (m - 1), a))
    for j in range(m - 1):
        for i in range(n): k = (i + 1) % n; fs.append((j * n + i, j * n + k, (j + 1) * n + k, (j + 1) * n + i))
    fs += [tuple(range(n))[::-1], tuple(range((m - 1) * n, m * n))]
    return mesh(vs, fs, mat, True, cs or None)

def curve(ctrl, n=24):  # smooth path through points
    c = [Vector(p) for p in ctrl]; c = [2 * c[0] - c[1]] + c + [2 * c[-1] - c[-2]]; out = []
    for i in range(n + 1):
        t = i / n * (len(c) - 3); k = min(int(t), len(c) - 4); t -= k; a, b, d, e = c[k:k + 4]
        out.append(.5 * ((2 * b) + (d - a) * t + (2 * a - 5 * b + 4 * d - e) * t * t + (3 * b - a - 3 * d + e) * t ** 3))
    return out

def box(x, y, z, mat, bev=.03):
    o = put(mesh([(i * x / 2, j * y / 2, k * z) for i in (-1, 1) for j in (-1, 1) for k in (0, 1)], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat, False))
    m = o.modifiers.new('b', 'BEVEL'); m.width = bev; m.segments = 3; return o

def tuck(h):
    for o in list(bpy.context.scene.collection.objects):
        x, y, z = o.location
        if not o.parent and not o.get('fixed') and abs(x) > 1.9 and .6 < y < 6.5: o.location = (x * .86, y + 1.4, z + h(x * .86, y + 1.4) - h(x, y))

def fbm(x, y, f=1, o=5, s=0): return noise.fractal(Vector((x * f + s, y * f - s, s)), 1, 2, o)

def land(h, mat, x=30, y0=-8, y1=60, n=260):  # finer near the camera
    global H; H = H or h
    vs = []
    for j in range(n + 1):
        t = j / n; y = y0 + (y1 - y0) * t ** 2.2
        for i in range(n + 1):
            u = 2 * i / n - 1; X = x * (abs(u) ** 1.7) * (1 if u > 0 else -1) * (1 + max(0, y) / 30); vs.append((X, y, h(X, y)))
    w = n + 1
    return put(mesh(vs, [(j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i) for j in range(n) for i in range(n)], mat))

def scatter(meshes, n, area, h, s=(.8, 1.2), hole=1.5, keep=None, tilt=.15, dens=1.6):
    x0, x1, y0, y1 = area; k = 0
    while k < n:
        t = R.random() ** dens; y = y0 + (y1 - y0) * t; w = (y + 9) / (y1 + 9); x = x0 * w + (x1 - x0) * w * R.random()
        k += 1
        if x * x + y * y < hole * hole or (keep and not keep(x, y)): continue
        put(R.choice(meshes), (x, y, h(x, y)), R.uniform(*s), (R.uniform(-tilt, tilt), R.uniform(-tilt, tilt), R.random() * tau))['fixed'] = 1

def grass(mat, tall=.26, blades=110, spread=.34, wide=.011):
    out = []
    for _ in range(4):
        vs, fs = [], []
        for _ in range(blades):
            a, d = R.random() * tau, spread * R.random() ** .6; x, y = cos(a) * d, sin(a) * d; H = tall * R.uniform(.45, 1.15); b = R.random() * tau; lean = R.uniform(.1, .6) * H; f = R.random() * tau; k = len(vs)
            for t in (0, .35, .7, 1):
                w = wide * (1 - t * .92); X = x + cos(b) * lean * t * t; Y = y + sin(b) * lean * t * t
                vs += [(X - cos(f) * w, Y - sin(f) * w, H * t), (X + cos(f) * w, Y + sin(f) * w, H * t)]
            fs += [(k + i, k + i + 1, k + i + 3, k + i + 2) for i in (0, 2, 4)]
        out.append(mesh(vs, fs, mat))
    return out

def pine(needle, bark, H=3.2, W=1.15, snow=None, lights=None):
    vs, fs, sv, sf = [], [], [], []; root = []
    n = 120
    for i in range(n):
        t = (i / n) ** .85; z = .35 + (H - .4) * t; L = W * (1 - t) ** .8 * R.uniform(.8, 1.1) + .06; a = i * 2.4 + R.random() * .4; d = Vector((cos(a), sin(a), 0)); s = Vector((-sin(a), cos(a), 0))
        m = int(26 + 90 * L)
        for j in range(m):
            u = (j + .5) / m; p = d * L * u + Vector((0, 0, z - .32 * L * u + .22 * L * u ** 3)); q = R.uniform(.08, .17) * (1.15 - .5 * u) * (1 + L * .5); sg = R.choice((-1, 1))
            v = (d * R.uniform(.3, .9) + s * sg * R.uniform(.5, 1.1) + Vector((0, 0, R.uniform(-.45, .35)))).normalized() * q; w = v.cross(Vector((R.random(), R.random(), 1))).normalized() * .014
            k = len(vs); vs += [p - w, p + w, p + v]; fs.append((k, k + 1, k + 2))
        if snow and R.random() < .8:
            k = len(sv); c = 5
            for j in range(c + 1):
                u = .3 + .7 * j / c; p = d * L * u + Vector((0, 0, z - .32 * L * u + .22 * L * u ** 3 + .015)); w = .11 * L ** .5 * sin(pi * (.12 + .8 * j / c)) * R.uniform(.8, 1.2)
                sv += [p - s * w - Vector((0, 0, .03)), p + Vector((0, 0, .045)), p + s * w - Vector((0, 0, .03))]
            sf += [(k + 3 * j + e, k + 3 * j + e + 1, k + 3 * j + e + 4, k + 3 * j + e + 3) for j in range(c) for e in (0, 1)]
        if lights and i % 2 == 0: root.append((d * L * .97 + Vector((0, 0, z - .1 * L)), i))
    return [mesh(vs, fs, needle, False), lathe([(.1, 0), (.08, H * .4), (.02, H * .95)], bark, 10)] + ([mesh(sv, sf, snow)] if snow else []), root

def leafy(leaf, bark, H=2.4, r=1.1, n=9000, size=.06):
    vs, fs = [], []; blobs = [(Vector((R.uniform(-.7, .7) * r, R.uniform(-.7, .7) * r, H + R.uniform(-.4, .6) * r)), r * R.uniform(.45, .75)) for _ in range(9)]
    for _ in range(n):
        c, q = R.choice(blobs); v = Vector((R.gauss(0, 1), R.gauss(0, 1), R.gauss(0, 1))).normalized(); p = c + v * q * R.uniform(.75, 1.05); a = v.orthogonal().normalized(); a.rotate(Matrix.Rotation(R.random() * tau, 3, v)); b = v.cross(a) * .55; a = (a + v * R.uniform(-.5, .5)) * size; b *= size; k = len(vs)
        vs += [p - a, p + b, p + a, p - b]; fs.append((k, k + 1, k + 2, k + 3))
    return [mesh(vs, fs, leaf, False), lathe([(.16, 0), (.11, H * .5), (.05, H)], bark, 12)]

def many(ms, at, s=1, r=0):
    for m in ms: put(m, at, s, (0, 0, r))

def flower(petal, mid, stem, n=6, w=.45, L=.11):
    vs, fs = [], []
    for i in range(n):
        a = i / n * tau; k = len(vs)
        for t, q in ((0, .15), (.4, 1), (.8, .8), (1, .1)):
            for e in (-1, 1): vs.append((cos(a) * L * t - sin(a) * L * w * q * e, sin(a) * L * t + cos(a) * L * w * q * e, .03 * t * t))
        fs += [(k + j, k + j + 1, k + j + 3, k + j + 2) for j in (0, 2, 4)]
    return mesh(vs, fs, petal), mid, tube([(0, 0, 0), (.01, 0, .15), (0, 0, .3)], .007, stem, 6)

def bloom(f, at, s=1, tip=.6, turn=0):
    g = group(at, s, (0, 0, turn)); g['fixed'] = 1; put(f[2], parent=g); h = group((0, 0, .3)); h.parent = g; h.rotation_euler = (tip, 0, 0); put(f[0], parent=h); put(f[1], (0, 0, .015), .03 if f[1].name[0] == 'o' else 1, parent=h)

# ---------- light and sky ----------
def sky(top, low, cloud=None, amount=.5, stars=0, power=1, under=None):
    w = data.worlds.new('w'); bpy.context.scene.world = w; w.use_nodes = True; n, l = w.node_tree.nodes, w.node_tree.links
    d = n.new('ShaderNodeTexCoord').outputs['Generated']; s = n.new('ShaderNodeSeparateXYZ'); l.new(d, s.inputs[0])
    r = n.new('ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position = .0; e[0].color = rgb(low); e[1].position = .55; e[1].color = rgb(top); l.new(s.outputs[2], r.inputs[0]); c = r.outputs[0]
    def add(kind, scale, lo, hi, colour, stretch):
        nonlocal c
        m = n.new('ShaderNodeMapping'); m.inputs['Scale'].default_value = stretch; l.new(d, m.inputs[0]); t = n.new(kind); t.inputs['Scale'].default_value = scale; l.new(m.outputs[0], t.inputs['Vector'])
        if kind == 'ShaderNodeTexNoise': t.inputs['Detail'].default_value = 9; t.inputs['Roughness'].default_value = .56
        q = n.new('ShaderNodeValToRGB'); q.color_ramp.elements[0].position = lo; q.color_ramp.elements[1].position = hi
        if kind != 'ShaderNodeTexNoise': q.color_ramp.elements[0].color = (1, 1, 1, 1); q.color_ramp.elements[1].color = (0, 0, 0, 1)
        l.new(t.outputs[0], q.inputs[0]); x = n.new('ShaderNodeMix'); x.data_type = 'RGBA'; l.new(q.outputs[0], x.inputs[0]); l.new(c, x.inputs[6]); x.inputs[7].default_value = colour; c = x.outputs[2]
    if stars: add('ShaderNodeTexVoronoi', 95, .02, .075, (stars, stars, stars * 1.05, 1), (1, 1, 1))
    if cloud: add('ShaderNodeTexNoise', 2.6, .62 - amount * .2, .78 - amount * .12, rgb(cloud), (1, 1, 3.4))
    b = n['Background']; l.new(c, b.inputs[0]); b.inputs[1].default_value = power

def sun(colour, power, soft=4):
    o = data.objects.new('s', data.lights.new('s', 'SUN')); o.data.energy = power; o.data.color = rgb(colour)[:3]; o.data.angle = radians(soft); o.rotation_euler = Vector((3.6, 4.6, -6.2)).to_track_quat('-Z', 'Y').to_euler(); bpy.context.scene.collection.objects.link(o)

def lamp(at, colour, power, size=.2):
    o = data.objects.new('p', data.lights.new('p', 'POINT')); o.data.energy = power; o.data.color = rgb(colour)[:3]; o.data.shadow_soft_size = size; o.location = at; bpy.context.scene.collection.objects.link(o)

def rocks(n, area, h, mat, s=(.05, .2), **k): scatter([ball(mat, .35, 1.6, 20, 12) for _ in range(5)], n, area, h, s, tilt=3, **k)

# ---------- the scenes ----------
def meadow(g1='#3f8a24', g2='#6fb233', hills=.42):
    h = lambda x, y: G + (.05 * fbm(x, y, .5) if y < 3 else 0) + max(0, y - 2.2) ** 1.35 * .055 * (1 + .9 * fbm(x, y, .13, 3, 5)) * hills - max(0, 1 - ((x * x + y * y) ** .5) / 2.6) * .03
    land(h, P('#35591c', .95, ('#4f7a26', 1.2))); scatter(grass(P(g1, .6, (g2, 1.5), vary=.35, sss=.0)), 8500, (-11.5, 11.5, -3, 16), h, (.7, 1.25), 1.2, dens=1.5)
    scatter(grass(P(g1, .7, (g2, 1.5), vary=.35), .5, 60, .8, .03), 2600, (-22, 22, 13, 46), h, (.8, 1.5), dens=1.1)
    return h

def hills():
    global FOG; FOG = ('#b9dcf2', 22, 95, .7); sky('#2f7fd6', '#bfe2f7', '#ffffff', .34, power=1.05); sun('#fff0d2', 4.6); h = meadow()
    st = P('#4a8a2c', .7); y = ball(P('#f2b400', .8, bump=(60, .6)), nu=16, nv=10)
    fl = [flower(P(c, .55, sss=.2), y, st, n, w, L) for c, n, w, L in (('#ffffff', 11, .22, .1), ('#ff6f9f', 7, .4, .1), ('#ffd23c', 6, .5, .08), ('#8f7bf0', 6, .42, .09))]
    for _ in range(190):
        x, yy = R.uniform(-6, 6), -1.6 + 11 * R.random() ** 1.4
        if x * x + yy * yy > 4.2: bloom(R.choice(fl), (x, yy, h(x, yy)), R.uniform(.9, 1.5), R.uniform(.5, 1.1), R.uniform(-.6, .6))
    t = [leafy(P('#3f8a2c', .6, vary=.25), P('#5a4030', .9)) for _ in range(2)]
    for x, yy, s in ((-5.6, 12, 1.2), (5.2, 10.5, 1), (8.5, 17, 1.4), (-10, 20, 1.6), (1.5, 24, 1.5), (-3, 27, 1.4), (12, 26, 1.7)): many(R.choice(t), (x, yy, h(x, yy) - .1), s, R.random() * 6)

def beach():
    global FOG; FOG = ('#cfeaf6', 25, 120, .7); sky('#2b86d9', '#c9ecfa', '#ffffff', .25, power=1.1); sun('#fff1d6', 4.8)
    h = lambda x, y: G + .04 * fbm(x, y, .7) + .012 * sin(y * 9 + 2.2 * fbm(x, y, .5)) - max(0, y - 3.4 - .5 * fbm(x, 0, .3)) * .1
    land(h, P('#e3c08a', .95, ('#f3dcae', 2), (90, .5)))
    sea = P('#0d8fa8', .06, ('#1fb3bd', .25), (1.6, .55)); s = land(lambda x, y: G - .22 + .035 * sin(y * 1.7 + fbm(x, y, .4) * 3) * min(1, max(0, (y - 5) / 6)), sea, 60, 4.2, 220, 160)
    foam = P('#ffffff', .8, bump=(14, .9))
    for k, y0 in enumerate((5.65, 6.5, 8.4)): put(tube([(x * .25, y0 + .5 * fbm(x * .25, 0, .3) + .16 * fbm(x * .25, 3, 1.3, 3, k), G - .2) for x in range(-60, 61)], lambda t, k=k: .055 / (1 + k * .5) * (1 + .5 * sin(t * 90)), foam, 8), s=(1, 1.6, .55))
    g = group((2.95, 3.4, G - .1), 1, (.2, -.16, 0)); put(lathe([(.035, 0), (.035, 2.75)], P('#f4f1ea', .4), 12), parent=g)
    n = 96; vs = [(1.5 * q * cos(i / n * tau), 1.5 * q * sin(i / n * tau), 2.75 - .62 * q * q - .03 * abs(sin(i / n * tau * 4)) * q) for q in [j / 10 for j in range(11)] for i in range(n)]
    put(mesh(vs, [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(10) for i in range(n)], P('#ffffff', .8, attr=True), True, [rgb('#e8334a') if int(i / 12) % 2 else rgb('#fff6ea') for _ in range(11) for i in range(n)]), parent=g)
    b = group((-2.45, 1.5, h(-2.45, 1.5))); put(lathe([(.2, 0), (.3, .46), (.32, .47), (.3, .44), (.27, .4)], P('#1f8fe0', .3, coat=.6)), parent=b); put(ball(P('#e3c08a', .95, bump=(90, .5)), .08), (0, 0, .42), (.27, .27, .13), parent=b); put(tube(curve([(-.31, 0, .45), (-.2, -.16, .62), (.2, -.16, .62), (.31, 0, .45)]), .018, P('#ffd23c', .35, coat=.5)), parent=b)
    star = lathe([(0, 0)], P('#ffffff')) if 0 else ball(P('#ee7238', .8, ('#f59a4e', 9), (40, .8)), fn=lambda v, a, b: Vector((v.x, v.y, v.z * .28 * (.6 + .4 * abs(cos(2.5 * a))))) * (.42 + .58 * abs(cos(2.5 * a)) ** 1.6), nu=80)
    put(star, (2.15, .75, h(2.15, .75) + .04), .3, (0, .1, .4)); put(star, (-1.7, 3.1, h(-1.7, 3.1) + .04), .2, (0, .1, 1.4))
    sh = [ball(P(c, .4, (c2, 14), coat=.3), fn=lambda v, a, b: Vector((v.x, v.y * .8, v.z * .4 * (1 + .1 * sin(a * 14)))), nu=70) for c, c2 in (('#f7d9c9', '#e8a58c'), ('#fff4e6', '#d9b894'))]
    scatter(sh, 60, (-6, 6, -2, 5), h, (.04, .1), 2, tilt=.5); rocks(26, (-7, 7, 0, 5), h, P('#8f8478', .9, ('#b0a698', 4), (18, .6)), (.03, .09), hole=2.1)
    for x, y, s in ((-9, 16, 1), (-10.5, 18, 1.5)): put(ball(P('#7d746a', .9, ('#9a9084', 2), (4, 1)), .4, 1.2), (x, y, G - .3), (s * 1.6, s, s))
    q = group((-4.7, 26, G - .1), 1.25); put(ball(P('#c9303f', .4), fn=lambda v, a, b: Vector((v.x * 1.1, v.y * .4, min(v.z, 0) * .4))), parent=q); put(mesh([(0, 0, .1), (0, 0, 2.5), (-1.1, .1, .25), (.08, 0, .1), (.08, 0, 2.2), (.8, .1, .25)], [(0, 1, 2), (3, 4, 5)], P('#fffaf0', .8), False), parent=q)

def undersea():
    global FOG; FOG = ('#0f7f9e', 9, 30, .96); sky('#7fe3ee', '#0f7f9e', power=.95); sun('#c4fbff', 4.2, 7)
    h = lambda x, y: G + .07 * fbm(x, y, .45) + .018 * sin(y * 7 + 3 * fbm(x, y, .4)) + max(0, y - 5) * .06
    land(h, P('#d9c391', .95, ('#efe0b4', 1.5), (70, .5)))
    rock = P('#5b6a70', .95, ('#7d6f8a', 2.2), (7, 1)); rocks(70, (-7, 7, .5, 12), h, rock, (.05, .22), hole=2.2)
    for x, y, s in ((-3.6, 3.4, .95), (3.7, 3.8, 1.1), (-5.5, 7, 1.6), (5.8, 8, 1.8), (.4, 10, 1.3)): put(ball(rock, .45, 1.3), (x, y, G + .1), (s, s * .8, s * .75), (0, 0, x))
    def coral(c, x, y, s):
        m = P(c, .7, bump=(40, .7), sss=.25); g = group((x, y, h(x, y)), s, (0, 0, x))
        def limb(p, d, r, k):
            q = [p]
            for _ in range(5): d = (d + Vector((R.uniform(-.25, .25), R.uniform(-.25, .25), .12))).normalized(); q.append(q[-1] + d * .085)
            put(tube(q, lambda t: r * (1 - .25 * t), m, 10), parent=g); put(ball(m, nu=12, nv=8), q[-1], r * .8, parent=g)
            if k:
                for _ in range(3): limb(q[-1], (d + Vector((R.uniform(-.9, .9), R.uniform(-.9, .9), .2))).normalized(), r * .74, k - 1)
        for _ in range(4): limb(Vector((R.uniform(-.1, .1), R.uniform(-.1, .1), 0)), Vector((R.uniform(-.6, .6), R.uniform(-.6, .6), 1)).normalized(), .055, 2)
    for a in (('#ff5f7a', 2.75, 1.9, 1.25), ('#ff8f3a', -2.6, 2.2, 1.1), ('#c070f0', -3.9, 4.2, 1.7), ('#ffce3a', 4, 4.6, 1.8), ('#ff6fb0', 1.5, 6, 1.5)): coral(*a)
    brain = ball(P('#d98ac9', .8, ('#8f4f9a', 13), (13, 1.6)), .05); put(brain, (-2.35, 1.25, G + .06), (.3, .3, .24)); put(brain, (3.4, 2.7, G + .1), (.45, .45, .35))
    sp = P('#f0a030', .85, bump=(25, 1), sss=.2)
    for x, y, H, r in ((2.35, 2.9, .75, .11), (2.6, 3.05, .55, .1), (2.2, 3.15, .4, .09), (-3.1, 3, .7, .12), (-2.85, 3.2, .5, .1)): put(lathe([(r * .7, 0), (r, H * .6), (r * 1.1, H), (r * .8, H + .01), (r * .6, H * .6)], sp, 24), (x, y, h(x, y)))
    kelp = P('#3f8f3a', .5, ('#86b53a', 3), sss=.2)
    for _ in range(46):
        x = R.choice((-1, 1)) * R.uniform(2.3, 6.5); y = R.uniform(1.8, 9); H = R.uniform(1.4, 3.6); f = R.random() * 6; q = [Vector((x + .16 * sin(f + t * 4) * t, y + .1 * cos(f + t * 3) * t, h(x, y) + H * t)) for t in [i / 26 for i in range(27)]]; vs = []
        for i, p in enumerate(q): w = .075 * sin(pi * min(.97, .15 + i / 27 * .85)) * (1 + .25 * sin(i * 2)); tw = f + i * .09; vs += [p - Vector((cos(tw) * w, sin(tw) * w, 0)), p + Vector((cos(tw) * w, sin(tw) * w, 0))]
        put(mesh(vs, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(26)], kelp))
    def fish(c, c2, x, y, z, s, d):
        g = group((x, y, z), s, (0, 0, 0 if d > 0 else pi)); m = P(c, .35, coat=.5); f = P(c2, .5)
        put(ball(m, fn=lambda v, a, b: Vector((v.x * 1.05, v.y * .34, v.z * .62 * (1 - .25 * v.x)))), parent=g); put(mesh([(-.85, 0, 0), (-1.55, .03, .55), (-1.35, 0, 0), (-1.55, .03, -.55)], [(0, 1, 2), (0, 2, 3)], f, False), parent=g); put(mesh([(.3, 0, .5), (-.1, 0, .95), (-.6, 0, .7), (-.6, 0, .3)], [(0, 1, 2, 3)], f, False), parent=g)
        put(lathe([(.0, .0)], f) if 0 else ball(P('#fff8f0', .6), nu=30, fn=lambda v, a, b: Vector((v.x * .12 + .22, v.y * .375, v.z * .56))), parent=g)
        for e in (-1, 1): put(ball(P('#ffffff', .2)), (.66, e * .23, .14), (.12, .06, .12), parent=g); put(ball(P('#101018', .1)), (.69, e * .28, .14), (.07, .03, .07), parent=g)
    for a in (('#ff8a1f', '#ffb347', -2.3, 3.2, 1.9, .26, 1), ('#ffd02e', '#fff0a0', 2.5, 4.2, 2.35, .24, -1), ('#3f7bf0', '#ffd23c', -2.9, 6.5, 2.9, .3, 1), ('#ff6f9f', '#ffb3cc', 3.5, 7, 1.9, .28, -1), ('#ff8a1f', '#ffb347', -3.4, 4.4, 1.35, .16, 1)): fish(*a)
    # sunbeams
    beam = data.materials.new('b'); beam.use_nodes = True; n, l = beam.node_tree.nodes, beam.node_tree.links; n.clear(); o = n.new('ShaderNodeOutputMaterial'); a = n.new('ShaderNodeAddShader'); t = n.new('ShaderNodeBsdfTransparent'); e = n.new('ShaderNodeEmission'); e.inputs[0].default_value = rgb('#a8f5ff'); e.inputs[1].default_value = .045; l.new(t.outputs[0], a.inputs[0]); l.new(e.outputs[0], a.inputs[1]); l.new(a.outputs[0], o.inputs[0])
    for x, w, y in ((-3, .5, 7), (-1.6, .3, 8), (.6, .6, 9), (2.4, .35, 7.5), (4, .6, 9), (-4.6, .7, 10)): put(mesh([(x - w * .5, y, 6), (x + w * .5, y, 6), (x + w * 1.6 - 1.2, y, G), (x - w * 1.6 - 1.2, y, G)], [(0, 1, 2, 3)], beam, False))

def space():
    sky('#07040f', '#1c1040', stars=5, power=.9); sun('#fff4e2', 5.2, 1); lamp((5, 3, 5), '#7a5cff', 260, 1.5)
    cr = [(R.uniform(-13, 13), R.uniform(2.6, 24), R.uniform(.35, 2)) for _ in range(60)] + [(-2.7, 1.3, .55), (2.7, 2.3, .7), (2.3, -.6, .3), (-2.2, 3.7, .8)]
    def h(x, y):
        z = G + .09 * fbm(x, y, .5, 6) + max(0, y - 7) * .012 * (1 + fbm(x, y, .15, 3))
        for a, b, r in cr:
            d = ((x - a) ** 2 + (y - b) ** 2) ** .5 / r
            if d < 1.7: z += r * (.2 * (d * d - 1) if d < 1 else .085 * (1.7 - d) / .7 * min(1, (d - .85) * 6))
        return z
    land(h, P('#8d83a8', .97, ('#b3a8c9', 1.2), (22, .55)), n=380); rocks(260, (-9, 9, -2, 16), h, P('#7d7399', .95, ('#a89dc0', 3), (14, .8)), (.02, .17), hole=1.9)
    put(ball(P('#d9763f', .85, ('#f2b27a', 1.4), (3, .4))), (4.9, 27, 3.7), 1.75); put(ball(P('#3f8fd0', .5, ('#e9f4fa', 2.2))), (-6.2, 34, 4.9), 1.25)
    v = []; n = 128; rs = (2.4, 2.75, 2.82, 3.4); vs = [(r * cos(i / n * tau), r * sin(i / n * tau), 0) for r in rs for i in range(n)]
    put(mesh(vs, [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in (0, 2) for i in range(n)], P('#e8d0a8', .8)), (-6.2, 34, 4.9), .72, (.35, .3, 0))
    g = group((-3.3, 5, h(-3.3, 5) + .12), .95, (0, .06, .3)); w, r = P('#f4f1ee', .25, coat=.6), P('#e02846', .3, coat=.6)
    put(lathe([(.28, .3), (.42, .7), (.46, 1.2), (.4, 1.7), (.27, 2.1)], w), parent=g); put(lathe([(.27, 2.1), (.13, 2.45), (0, 2.65)], r), parent=g); put(lathe([(.2, .1), (.27, .3)], P('#50505a', .35, metal=1)), parent=g)
    for i in range(3): a = i * tau / 3 - .5; put(mesh([(x, y, z) for y in (-.03, .03) for x, z in ((.36, .9), (.8, .3), (.78, -.1), (.3, .35))], [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], r, False), rot=(0, 0, a), parent=g)
    put(ball(P('#8a8f9c', .3, metal=1)), (.0, -.42, 1.45), (.19, .07, .19), parent=g); put(ball(P('#59d4ff', .1, glow=1.2)), (.0, -.46, 1.45), (.14, .06, .14), parent=g)

def sweets():
    global FOG; FOG = ('#ffd3e4', 14, 50, .85); sky('#ff9ec4', '#ffe3ee', '#ffffff', .6, power=1.05); sun('#fff0dc', 3.8, 6)
    h = lambda x, y: G + .06 * fbm(x, y, .5) + max(0, y - 3) ** 1.3 * .05 * (1 + .9 * fbm(x, y, .18, 3, 2)); land(h, P('#ffc4d9', .6, ('#ffdbe8', .8), (170, .5), sss=.0))
    spr = [tube([(-.05, 0, 0), (.05, 0, 0)], .016, P(c, .3, coat=.6), 8) for c in ('#ff4f7d', '#ffd23c', '#4fc3f0', '#8fdc5a', '#a56ff0', '#ffffff')]; scatter(spr, 1500, (-7, 7, -2.5, 9), lambda x, y: h(x, y) + .015, (.7, 1.2), 1.7)
    def lolly(x, y, H, s, c1, c2, r):
        g = group((x, y, h(x, y) - .05), 1, (.05, r, .1)); put(lathe([(.035, 0), (.035, H)], P('#fffaf2', .5), 12), parent=g); n, m = 160, 26; vs, fs, cs = [], [], []
        for sd in (-1, 1):
            k = len(vs)
            for j in range(m + 1):
                q = j / m
                for i in range(n): a = i / n * tau; vs.append((s * q * cos(a), sd * .13 * s * (1 - q ** 6) ** .5 * 1.1, H + s * .8 + s * q * sin(a))); cs.append(rgb(c1) if sin(a * 2 + q * 12) > 0 else rgb(c2))
            fs += [(k + j * n + i, k + j * n + (i + 1) % n, k + (j + 1) * n + (i + 1) % n, k + (j + 1) * n + i) for j in range(m) for i in range(n)]
        put(mesh(vs, fs, P('#ffffff', .12, attr=True, coat=1), True, cs), parent=g)
    for a in ((-2.55, 2.1, 1.25, .5, '#ff4f7d', '#fff4f7', -.08), (2.75, 2.8, 1.6, .58, '#22b0dc', '#f2fcff', .08), (-4, 5, 1.9, .75, '#ffb21f', '#fff8e6', .04), (4.4, 6.2, 2.1, .8, '#9a5fe8', '#f7f0ff', -.05), (1.6, 8, 1.7, .7, '#ff7a3a', '#fff2e8', .03), (-1.9, 9, 2, .8, '#5fc95a', '#f4fff0', 0)): lolly(*a)
    def gum(c, x, y, s): put(lathe([(.0, 0), (.95, 0), (1, .12), (.92, .7), (.68, 1.1), (.35, 1.27), (0, 1.3)], P(c, .5, bump=(150, 1.2), sss=.5)), (x, y, h(x, y) - .02), s)
    for i, (x, y, s) in enumerate(((2.2, .9, .2), (2.62, 1.25, .26), (-2.25, .7, .22), (-2.9, 1.5, .28), (3.3, 2, .3), (-3.3, 3, .34), (3.5, 4.2, .4), (-2.1, 4.6, .34), (2.2, 5, .3), (.3, 6.5, .4), (-5, 7, .6), (5.5, 9, .7))): gum(('#ff5f8f', '#ffc21f', '#52c7a0', '#9a6ff0', '#ff8a3a', '#4fb4f0')[i % 6], x, y, s)
    for x, y, s, r in ((-3.5, 3.7, 1.1, .1), (3.2, 5.4, 1.3, -.1), (-.4, 11, 1.7, .05)):
        put(tube(curve([(0, 0, 0), (0, 0, .8), (0, 0, 1.6), (.12, 0, 1.95), (.42, 0, 2.05), (.68, 0, 1.85), (.72, 0, 1.55)], 90), .1, P('#ffffff', .15, attr=True, coat=1), 24, lambda t, a: rgb('#e81f3f') if sin(a + t * 42) > .1 else rgb('#fffaf7')), (x, y, h(x, y) - .05), s, (0, r, r * 3))
    fl = P('#ffb8d6', .9, bump=(5, 1), sss=.6)
    for x, y, s in ((-9, 20, 2.4), (8.5, 24, 3), (0, 32, 3.2)):
        for i in range(9): put(ball(fl, .2, 2), (x + R.uniform(-1, 1) * s, y + R.uniform(-.4, .4), h(x, y) + s * (1.2 + R.uniform(-.2, .6))), s * R.uniform(.45, .7))
        put(lathe([(.25, 0), (.2, s * 1.2)], P('#fffaf2', .5)), (x, y, h(x, y)))

def forest():
    global FOG; FOG = ('#a9d6a0', 9, 38, .93); sky('#d9f0b8', '#a9d6a0', power=.85); sun('#fff0b8', 4.8, 3)
    h = lambda x, y: G + .1 * fbm(x, y, .5) + max(0, y - 3) * .05 * (1 + fbm(x, y, .2, 3)); land(h, P('#33511c', .97, ('#5a4326', .9), (22, .9)))
    scatter(grass(P('#3f7d25', .7, ('#7fae38', 1.5), vary=.35), .15, 80, .3), 4600, (-11, 11, -3, 14), h, (.6, 1.3), 1.4)
    fr = P('#3a8a2f', .55, vary=.3, sss=.1); vs, fs = [], []
    for i in range(11):
        a = i / 11 * tau + R.random() * .3; L = R.uniform(.45, .7)
        for j in range(22):
            t = (j + 1) / 23; p = Vector((cos(a) * L * t, sin(a) * L * t, .45 * sin(t * 2.2) * L * 1.3)); w = .14 * (1 - t) ** .7 * L * 1.6
            for e in (-1, 1): s = Vector((-sin(a) * e, cos(a) * e, -.15)); f = Vector((cos(a), sin(a), 0)); k = len(vs); vs += [p, p + s * w + f * w * .5, p + f * .035 + s * w * .5]; fs.append((k, k + 1, k + 2))
    fern = mesh(vs, fs, fr, False); scatter([fern], 150, (-6.5, 6.5, .8, 13), h, (.7, 1.4), 2.35, tilt=.1)
    bark = P('#4a3524', .97, ('#6f5a3c', 3), (5, 1.6))
    for x, y, r in ((-3.7, 4.2, .4), (3.9, 4.8, .46), (-2.2, 9, .42), (2.6, 10, .5), (-6, 8, .6), (6.4, 9, .6), (.2, 14, .5), (-4.4, 14, .6), (5, 16, .6), (-9, 15, .7), (9.5, 17, .8), (-1.6, 19, .6), (2.4, 21, .7), (-7, 22, .8), (7.5, 24, .8)):
        n = 40; put(mesh([((r * (1 + 1.3 * math.exp(-z * 2.2) * (.6 + .4 * sin(a * 5 + x))) * (1 + .13 * noise.noise(Vector((cos(a) * 2 + x, sin(a) * 2, z * .7))))) * cos(a), (r * (1 + 1.3 * math.exp(-z * 2.2) * (.6 + .4 * sin(a * 5 + x)))) * sin(a), z) for z in [j * .22 for j in range(56)] for a in [i / n * tau for i in range(n)]], [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(55) for i in range(n)], bark), (x, y, h(x, y) - .1), 1, (0, R.uniform(-.04, .04), 0))
    lv = leafy(P('#5fae35', .6, vary=.3, sss=.2), bark, 5.4, 2.6, 14000, .1)
    for x, y in ((-5, 9), (5.6, 10), (0, 15), (-9, 16), (10, 18)): put(lv[0], (x, y, 0), 1, (0, 0, x))
    stem, dot = P('#f2e6cc', .7, bump=(20, .3), sss=.3), P('#fff8ec', .8)
    def shroom(x, y, s, c, r=0):
        g = group((x, y, h(x, y) - .03), s, (0, r, x)); put(lathe([(.17, 0), (.13, .2), (.1, .5), (.12, .72)], stem, 28), parent=g); put(lathe([(.1, .66), (.5, .6), (.53, .64), (.48, .8), (.33, .97), (.15, 1.05), (0, 1.07)], P(c, .3, ('#c41f2a', 5), coat=.5, sss=.2)), parent=g)
        for i in range(15): a, t = i * 2.4, (i + .5) / 15; q = .47 * t ** .5; put(ball(dot, .15, 2, 14, 8), (q * cos(a), q * sin(a), .64 + .43 * (1 - (q / .53) ** 2) ** .62), (.06, .06, .03), parent=g)
    for a in ((-2.45, 1.7, .95, '#e8333c', .08), (-2.05, 1.95, .5, '#e8333c', -.1), (2.6, 1.8, .8, '#e8333c', -.08), (3, 2.4, 1.15, '#e8333c', .05), (2.2, 1.35, .38, '#e8333c', .1), (-3.3, 3, 1.1, '#e8333c', 0), (1.9, 5, .9, '#e8333c', 0), (-1.7, 5.4, .8, '#e8333c', 0)): shroom(*a)
    ff = ball(P('#fff3a0', glow=9), nu=8, nv=6); [put(ff, (R.uniform(-5, 5), R.uniform(2.5, 10), R.uniform(.2, 3)), R.uniform(.012, .026)) for _ in range(60)]
    rocks(30, (-6, 6, 1, 8), h, P('#6f7466', .95, ('#4f7a35', 2.2), (9, .8)), (.07, .24), hole=2.4)

def easter():
    global FOG; FOG = ('#d5ecf7', 22, 95, .7); sky('#5fb0ee', '#dff2fb', '#ffffff', .34, power=1.1); sun('#fff2d6', 4.4); h = meadow('#4a9a2a', '#86c43c')
    def egg(x, y, s, cs, r):
        n, m = 96, 70; vs, fs, c = [], [], []
        for j in range(m + 1):
            b = j / m * pi; z = -cos(b)
            for i in range(n):
                a = i / n * tau; q = sin(b) * .74 * (1 - .13 * z); vs.append((q * cos(a), q * sin(a), z)); w = z + .09 * abs(((a / tau * 10) % 1) * 2 - 1); d = min(abs(z - e) for e in (-.62, .72)); c.append(rgb(cs[1]) if -.16 < w < .1 else rgb(cs[2]) if .1 <= w < .28 or -.34 < w <= -.16 else rgb(cs[3]) if d < .07 else rgb(cs[0]))
        fs = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(m) for i in range(n)]
        put(mesh(vs, fs, P('#ffffff', .28, attr=True, coat=.7), True, c), (x, y, h(x, y) + s * .86), s, (r, r * .6, x))
    for a in ((-2.45, 1.4, .42, ('#ff8fb8', '#ffffff', '#ffd84a', '#ffffff'), .25), (-3.1, 2.4, .48, ('#6fc6f5', '#ffe27a', '#ffffff', '#ff7eac'), -.2), (2.5, 1.6, .44, ('#ffd84a', '#ff7eac', '#ffffff', '#7a6ff0'), -.25), (3.15, 2.5, .5, ('#b79af5', '#ffffff', '#8fe0c0', '#ffe27a'), .2), (2.1, 3.6, .36, ('#8fe0c0', '#ffffff', '#ff8fb8', '#ffffff'), .3), (-2, 4.2, .38, ('#ff9f6a', '#fff4d8', '#6fc6f5', '#ffffff'), .1)): egg(*a)
    tr = lathe([(.02, 0), (.028, .05), (.04, .085), (.05, .095), (.036, .085), (.02, .03)], P('#ff9a1a', .5, sss=.3), 20); st = P('#4f9a35', .6); df = flower(P('#ffe03a', .5, sss=.3), tr, st, 6, .42, .11); tr.name = 'trumpet'
    for _ in range(120):
        x, y = R.uniform(-5.5, 5.5), .3 + 8 * R.random() ** 1.3
        if x * x + y * y > 5: bloom(df, (x, y, h(x, y)), R.uniform(1.3, 2), R.uniform(.9, 1.35), R.uniform(-.7, .7))
    fur, pk = P('#fbf6f0', .95, bump=(55, .8), sheen=.6), P('#ffb3c4', .8)
    g = group((2.75, 5, h(2.75, 5)), .82, (0, 0, -.35)); put(ball(fur), (0, 0, .55), (.55, .6, .6), parent=g); put(ball(fur), (0, -.3, 1.25), (.42, .4, .4), parent=g); put(ball(fur, .1, 4), (0, .6, .4), .2, parent=g)
    for e in (-1, 1):
        put(ball(fur), (e * .16, -.2, 1.95), (.11, .07, .42), (0, e * .15, 0), parent=g); put(ball(pk), (e * .16, -.255, 1.95), (.065, .04, .32), (0, e * .15, 0), parent=g); put(ball(P('#1c1418', .08)), (e * .16, -.64, 1.33), .055, parent=g); put(ball(fur), (e * .25, -.5, .1), (.17, .3, .12), parent=g); put(ball(fur), (e * .09, -.68, 1.16), (.11, .08, .085), parent=g)
    put(ball(pk), (0, -.75, 1.22), (.05, .035, .035), parent=g)
    t = leafy(P('#ffc2d8', .6, ('#ffffff', 2), sss=.3), P('#5a4030', .9), 2.4, 1.2, 12000, .05)
    for x, y, s in ((-4.8, 9, 1.05), (6.4, 12, 1.2), (-9, 17, 1.4), (0, 21, 1.3)): many(t, (x, y, h(x, y) - .1), s, x)

def pumpkin(m, stem, x, y, z, s, face=True, r=0):
    g = group((x, y, z), s, (0, 0, r)); rib = lambda a: 1 - .13 * abs(cos(a * 5)) ** 8 if 0 else 1 - .1 * (1 - abs(sin(a * 5))) ** 2
    put(ball(m, fn=lambda v, a, b: Vector((v.x * rib(a), v.y * rib(a), (v.z * .78 - .16 * math.exp(-(v.x ** 2 + v.y ** 2) * 9) * (1 if v.z > 0 else -1)) * (.95 + .05 * rib(a)) + .76)), nu=160, nv=48), parent=g)
    put(tube(curve([(0, 0, 1.3), (.03, 0, 1.55), (.14, .02, 1.75)]), lambda t: .13 - .05 * t, stem, 10), parent=g)
    if face:
        gl = P('#ffb52e', glow=7)
        def cut(pts):  # flat shape wrapped on the front
            c = Vector((sum(p[0] for p in pts) / len(pts), 0, sum(p[1] for p in pts) / len(pts))); vs = [c] + [Vector((p[0], 0, p[1])) for p in pts]; vs2 = []
            for v in vs: k = (v.z - .76) / .78; q = max(.02, 1 - v.x ** 2 - k * k) ** .5; vs2.append((v.x, -q * .985 - .012, v.z))
            put(mesh(vs2, [(0, i, i % len(pts) + 1) for i in range(1, len(pts) + 1)], gl, False), parent=g)
        def fine(pts, n=8): return [tuple(Vector(a).lerp(Vector(b), i / n)) for a, b in zip(pts, pts[1:] + pts[:1]) for i in range(n)]
        for e in (-1, 1): cut(fine([(e * .5, .86), (e * .3, 1.17), (e * .13, .86)]))
        cut(fine([(-.07, .72), (0, .84), (.07, .72)]))
        for x0 in range(-5, 5): a, b = x0 * .115, (x0 + 1) * .115; f = lambda x: .36 + .55 * x * x; up = .2 if x0 % 3 else .1; cut([(a, f(a) + .02), (b, f(b) + .02), (b, f(b) + up), (a, f(a) + up)])

def halloween():
    global FOG; FOG = ('#5a3a72', 10, 42, .9); sky('#120a26', '#7a4585', '#33204a', .5, stars=2.5, power=.75); sun('#b9b0ff', 3.2, 3)
    h = lambda x, y: G + .07 * fbm(x, y, .5) + max(0, y - 4) * .06 * (1 + fbm(x, y, .16, 3)); land(h, P('#2c2119', .97, ('#46331f', 1.3), (20, .9)))
    scatter(grass(P('#4a4a22', .8, ('#6b5a2a', 1.5), vary=.4), .22, 60), 3000, (-11, 11, -2.5, 16), h, (.6, 1.3), 1.6)
    lf = [mesh([(0, -.09, 0), (.055, 0, .025), (0, .09, .0), (-.055, 0, .03)], [(0, 1, 2, 3)], P(c, .7, vary=.3)) for c in ('#c9541a', '#8a3a14', '#d98a22')]; scatter(lf, 900, (-7, 7, -2.5, 9), lambda x, y: h(x, y) + .02, (.7, 1.3), 1.7, tilt=.5)
    pm, st = P('#e8641a', .4, ('#f58a2a', 1.6), (9, .25), coat=.35, sss=.1), P('#5f6a2c', .8, bump=(12, .8))
    for x, y, s, f, r in ((-2.6, 1.6, .55, 1, .32), (2.65, 1.9, .66, 1, -.3), (-3.2, 2.7, .42, 0, 1), (3.5, 3, .45, 0, 2), (2.05, 1.1, .27, 0, 0), (-2.1, 3.9, .5, 1, .2), (3, 6, .7, 1, -.2), (-4.4, 5.4, .75, 1, .3)):
        pumpkin(pm, st, x, y, h(x, y) - .05, s, f, r)
        if f: lamp((x * .93, y - s * 1.45, h(x, y) + s * .75), '#ff9a2e', 14 * s, .12)
    put(ball(P('#ffe9b0', glow=2.6, noise2=('#d9b878', .9))), (7.2, 44, 5.4), 2.1)
    dk, win = P('#1c1426', .9), P('#ffae35', glow=5); g = group((-5.2, 19, h(-5.2, 19) - .3), 1.12, (0, 0, .3))
    def house(x, w, H, rf): b = box(w, w, H, dk); b.parent = g; b.location = (x, 0, 0); put(lathe([(w * .85, 0), (w * .3, rf * .55), (0, rf)], dk, 4, False), (x, 0, H), 1, (0, 0, pi / 4), parent=g)
    house(0, 2.4, 2.6, 1.5); house(-1.5, 1.1, 4, 1.9); house(1.45, .95, 3.3, 1.6)
    for x, z, w in ((-.6, 1.5, .4), (.45, 1.5, .4), (-1.5, 3.1, .34), (1.45, 2.5, .3), (-.1, .3, .5)): put(mesh([(x - w / 2, -1.24, z), (x + w / 2, -1.24, z), (x + w / 2, -1.24, z + .55), (x, -1.24, z + .75), (x - w / 2, -1.24, z + .55)], [(0, 1, 2, 3, 4)], win, False), parent=g)
    bk = P('#1f1712', .95)
    def limb(g, p, d, L, r, k):
        q = [p]
        for _ in range(6): d = (d + Vector((R.uniform(-.3, .3), R.uniform(-.2, .2), .04))).normalized(); q.append(q[-1] + d * L / 6)
        put(tube(q, lambda t: r * (1 - .45 * t), bk, 8), parent=g)
        if k:
            for i in range(3): limb(g, q[3 + i], (d + Vector((R.uniform(-1, 1), R.uniform(-.7, .7), R.uniform(0, .5)))).normalized(), L * .66, r * .52, k - 1)
    for x, y, s in ((4.7, 9, 1.1), (-7, 11, 1.2), (8.5, 15, 1.5), (1.4, 17, 1.2)): limb(group((x, y, h(x, y) - .1), s), Vector(), Vector((0, 0, 1)), 1.7, .17, 3)

def bonfire():
    global FOG; FOG = ('#16244a', 12, 55, .85); sky('#04081c', '#22386e', '#1c2a50', .4, stars=4, power=.75); sun('#9fb4ff', 3, 3); h = lambda x, y: G + .06 * fbm(x, y, .5) + max(0, y - 6) * .055 * (1 + fbm(x, y, .14, 3))
    land(h, P('#2a3318', .97, ('#3c4420', 1.2))); scatter(grass(P('#46622a', .7, ('#66803a', 1.5), vary=.35), .2, 90), 5000, (-11, 11, -3, 15), h, (.6, 1.2), 1.3)
    log = P('#5a3a22', .9, ('#2a1a12', 3), (12, 1)); fl = data.materials.new('f'); fl.use_nodes = True; n, l = fl.node_tree.nodes, fl.node_tree.links; n.clear()
    o, t, e, x = n.new('ShaderNodeOutputMaterial'), n.new('ShaderNodeBsdfTransparent'), n.new('ShaderNodeEmission'), n.new('ShaderNodeMixShader'); lw = n.new('ShaderNodeLayerWeight'); lw.inputs[0].default_value = .35; r = n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].color = (1, .36, .03, 1); r.color_ramp.elements[1].color = (1, .06, .0, 1); m = n.new('ShaderNodeMapRange'); m.inputs[3].default_value = .85; m.inputs[4].default_value = 0
    l.new(lw.outputs['Facing'], r.inputs[0]); l.new(r.outputs[0], e.inputs[0]); e.inputs[1].default_value = 1.5; l.new(lw.outputs['Facing'], m.inputs[0]); l.new(m.outputs[0], x.inputs[0]); l.new(t.outputs[0], x.inputs[1]); l.new(e.outputs[0], x.inputs[2]); l.new(x.outputs[0], o.inputs[0])
    def fire(X, Y, s, p):
        g = group((X, Y, h(X, Y)), s)
        for i in range(12): a = i / 12 * tau; q = tube([(cos(a) * .75, sin(a) * .75, 0), (cos(a) * .1, sin(a) * .1, 1.05)], .085, log, 10); put(q, parent=g)
        for i in range(8): a = i / 8 * tau; put(tube([(cos(a) * .85 - sin(a) * .5, sin(a) * .85 + cos(a) * .5, .07), (cos(a) * .85 + sin(a) * .5, sin(a) * .85 - cos(a) * .5, .1)], .08, log, 10), parent=g)
        for i in range(17):
            a, d = i * 2.4, .42 * (i / 17) ** .5; H = R.uniform(1.1, 2.1) * (1 - d); put(ball(fl, fn=lambda v, a, b, k=i: Vector((v.x * (1 - (v.z + 1) * .46) + .22 * sin(v.z * 3 + k) * (v.z + 1) * .5, v.y * (1 - (v.z + 1) * .46) + .15 * cos(v.z * 4 + k) * (v.z + 1) * .5, v.z + .9)), nu=24, nv=24), (cos(a) * d, sin(a) * d, .2), (.24, .24, H * .52), parent=g)
        lamp((X, Y - .3 * s, h(X, Y) + 1.1 * s), '#ff7a26', p, .5 * s); sp = ball(P('#ff9a3a', glow=14), nu=6, nv=4); [put(sp, (X + R.gauss(0, .4) * s, Y + R.gauss(0, .3), h(X, Y) + R.uniform(1.2, 4) * s), R.uniform(.008, .02)) for _ in range(40)]
    fire(-3, 3.4, 1.05, 260); fire(4.6, 11, 1.2, 380); lamp((-2.6, -1, 1.6), '#ff8a3a', 40, 1)
    t = pine(P('#1f3a22', .8, vary=.3), P('#2a1d14', .9))[0]
    for x, y, s in ((3.4, 6.5, .95), (-5.6, 9, 1.2), (6.8, 9, 1.2), (-2, 14, 1.2), (1.6, 13, 1.1), (-8.5, 14, 1.5), (9, 16, 1.5), (-4.6, 18, 1.5), (4, 20, 1.5)): many(t, (x, y, h(x, y) - .1), s, x)
    b = P('#4a3524', .9, ('#6b5038', 4), (10, .8))
    for x, y, r in ((2.7, 2.3, .5), (3.3, 3.8, 1.2)): put(tube([(-.6, 0, .17), (.6, 0, .17)], .19, b, 24), (x, y, h(x, y)), 1, (0, 0, r))

def christmas():
    global FOG; FOG = ('#6f93c9', 14, 55, .85); sky('#0f2350', '#7d9fd6', '#5f7fb8', .4, stars=3, power=.85); sun('#d6e2ff', 2.1, 4)
    h = lambda x, y: G + .07 * fbm(x, y, .45) + max(0, y - 4) * .06 * (1 + fbm(x, y, .15, 3)); snow = P('#eef4ff', .7, ('#ffffff', 2), (60, .35), sss=.25); land(h, snow)
    nd, bk = P('#1f5a35', .7, vary=.2), P('#4a3322', .9); tr = pine(nd, bk, snow=snow)[0]; big, ends = pine(nd, bk, 3.4, 1.3, None, True); X, Y = -3.05, 3.3; many(big, (X, Y, h(X, Y) - .1), 1)
    lit = [ball(P(c, glow=g), nu=12, nv=8) for c, g in (('#ffd78a', 9), ('#ff5a4a', 7), ('#6fb8ff', 7), ('#ffd78a', 9))]; bb = [ball(P(c, .12, metal=.6, coat=1), nu=28, nv=18) for c in ('#d81f35', '#e8b23a', '#2f7fd0', '#d81f35')]
    tg = group((X, Y, h(X, Y) - .1))
    for p, i in ends: put(lit[i // 2 % 4], p + Vector((0, 0, .03)), .034, parent=tg); (i % 4 == 0) and put(bb[i // 4 % 4], p + Vector((0, 0, -.09)), .09, parent=tg)
    put(ball(P('#ffd45a', .25, glow=2.2, metal=.3), fn=lambda v, a, b: Vector((v.x, v.y, v.z * .3)) * (.45 + .55 * abs(cos(2.5 * a)) ** 1.8), nu=80), (X, Y, h(X, Y) + 3.38), .3, (pi / 2, 0, 0)); lamp((X + .3, Y - 1.5, 1.4), '#ffc070', 45, .8)
    for x, y, s in ((4.2, 6, 1.05), (-6, 7.5, 1.3), (6.4, 8.5, 1.3), (-2, 11, 1.2), (1.9, 12, 1.2), (-9, 13, 1.6), (9.4, 14, 1.6), (4.4, 17, 1.6), (-4.8, 18, 1.6), (0, 21, 1.6)): many(tr, (x, y, h(x, y) - .1), s, x)
    g = group((2.75, 2.5, h(2.75, 2.5) - .05), .74, (0, 0, -.25)); sm = P('#f3f8ff', .75, bump=(28, .5), sss=.3); ck, rd = P('#17141c', .6, bump=(30, .5)), P('#cf2338', .85, bump=(60, .8), sheen=.5)
    for z, r in ((.5, .6), (1.3, .45), (1.95, .33)): put(ball(sm, .03), (0, 0, z), r, parent=g)
    for e in (-1, 1): put(ball(ck), (e * .12, -.3, 2.04), .042, parent=g); put(tube(curve([(e * .4, 0, 1.4), (e * .75, -.05, 1.62), (e * 1.05, -.1, 1.95)]), .025, P('#4a3222', .9), 8), parent=g)
    for i in range(5): t = (i - 2) * .075; put(ball(ck), (t, -.305, 1.83 + 4 * t * t), .022, parent=g)
    for z in (1.15, 1.35, .7): put(ball(ck), (0, -.43 if z > 1 else -.58, z), .045, parent=g)
    put(lathe([(.05, 0), (.0, .42)], P('#f07a1f', .6, bump=(30, .5)), 14), (0, -.3, 1.94), 1, (pi / 2, 0, 0), parent=g); put(tube([(cos(a) * .32, sin(a) * .32, 1.66 + .02 * sin(a * 3)) for a in [i / 40 * tau for i in range(41)]], .085, rd, 14), parent=g); put(tube(curve([(.16, -.32, 1.64), (.22, -.45, 1.4), (.2, -.48, 1.08)]), .08, rd, 12), parent=g)
    put(lathe([(0, 0), (.44, 0), (.45, .04), (.28, .05), (.27, .5), (.25, .52), (0, .52)], P('#1f1a22', .7, sheen=.4)), (0, 0, 2.2), 1, (.05, .12, 0), parent=g); put(lathe([(.285, .06), (.285, .16)], rd), (0, 0, 2.2), 1, (.05, .12, 0), parent=g)
    for x, y, s, c, c2, r in ((-2.35, 1.5, .5, '#cf1f38', '#f5d27a', .3), (-2.9, 1.9, .42, '#1f7a4a', '#ffffff', -.2), (-1.95, 2.2, .36, '#2f6fc9', '#ffffff', .6), (2.15, 1.3, .36, '#8a4fc9', '#f5d27a', -.4)):
        q = group((x, y, h(x, y) - .02), s, (0, 0, r)); b = box(1, 1, .8, P(c, .35, coat=.4)); b.parent = q; rb = P(c2, .25, coat=.6)
        for a, d in ((1.02, .16), (.16, 1.02)): v = box(a, d, .82, rb, .01); v.parent = q
        for e in (-1, 1): put(tube(curve([(0, 0, .82), (e * .2, 0, 1.08), (e * .42, 0, 1.06), (e * .3, 0, .88), (0, 0, .83)]), .045, rb, 8), s=(1, 1.8, 1), parent=q)

def newyear():
    global FOG; FOG = ('#232a5c', 20, 90, .7); sky('#050719', '#38407f', '#1c2250', .4, stars=2.5, power=.8); sun('#a9b4ff', 1.3, 4)
    st = P('#3a3d52', .28, ('#4a4e66', 2), (14, .2), coat=.5); land(lambda x, y: G, st, 12, -8, 7.2, 40)
    for i in range(-12, 13): put(mesh([(i * .8 - .012, -8, G + .002), (i * .8 + .012, -8, G + .002), (i * .8 + .012, 7.2, G + .002), (i * .8 - .012, 7.2, G + .002)], [(0, 1, 2, 3)], P('#1a1c28', .8), False))
    for j in range(18): y = -7 + j * .8; put(mesh([(-12, y - .012, G + .002), (12, y - .012, G + .002), (12, y + .012, G + .002), (-12, y + .012, G + .002)], [(0, 1, 2, 3)], P('#1a1c28', .8), False))
    rl = P('#8a8fa6', .5, bump=(20, .3)); bl = lathe([(.1, 0), (.1, .06), (.05, .1), (.09, .3), (.05, .6), (.1, .66), (.1, .72)], rl, 20); [put(bl, (i * .34, 7, G)) for i in range(-24, 25)]; b = box(17, .3, .12, rl); b.location = (0, 7, G + .72)
    cf = [mesh([(-.045, -.025, 0), (.045, -.025, .008), (.045, .025, 0), (-.045, .025, .012)], [(0, 1, 2, 3)], P(c, .3, vary=.2, metal=.4)) for c in ('#e3174e', '#ffd23c', '#19b5d8', '#7ed957', '#e8c25a')]; scatter(cf, 900, (-6, 6, -2.5, 6.8), lambda x, y: G + .015, (.7, 1.3), 1.7, tilt=.4)
    land(lambda x, y: -4 + .05 * sin(y * 2 + 3 * fbm(x, y, .4)), P('#0d1230', .06, bump=(1.2, .5)), 60, 9, 60, 60)
    wm = [P(c, glow=g) for c, g in (('#ffcf7a', 5), ('#ffe7b8', 4), ('#ffb45a', 5), ('#a9d4ff', 3.5))]; dk = [P(c, .6) for c in ('#1a1f3d', '#222848', '#161a34')]
    for k in range(34):
        x = -30 + k * 1.85 + R.uniform(-.4, .4); y = R.uniform(40, 58); w = R.uniform(1.5, 2.6); H = R.uniform(4, 9.5) * (1 if abs(x) > 4 else .62); b = box(w, 1.6, H, R.choice(dk)); b.location = (x, y, -4); vs = {i: [[], []] for i in range(4)}
        for i in range(int(w / .3)):
            for j in range(int(H / .4) - 1):
                if R.random() < .26: v, f = vs[R.choice((0, 0, 1, 2, 3))]; q = len(v); X, Z = x - w / 2 + .15 + i * .3, -4 + .3 + j * .4; v += [(X, y - .82, Z), (X + .15, y - .82, Z), (X + .15, y - .82, Z + .22), (X, y - .82, Z + .22)]; f.append((q, q + 1, q + 2, q + 3))
        for i, (v, f) in vs.items(): f and put(mesh(v, f, wm[i], False))
    g = group((-7.4, 36, -4), 1.02); sn = P('#c9a565', .7, glow=.28, bump=(6, .5)); b = box(1.5, 1.5, 7, sn); b.parent = g; b = box(1.75, 1.75, 1.7, sn); b.parent = g; b.location = (0, 0, 7); put(lathe([(1.25, 0), (.5, 1), (.35, 1.3), (0, 2.8)], P('#3f5a55', .5), 4, False), (0, 0, 8.7), 1, (0, 0, pi / 4), parent=g)
    put(lathe([(0, 0), (.68, 0)], P('#fff4d2', glow=3.4)), (0, -.9, 7.85), 1, (pi / 2, 0, 0), parent=g)
    for a, L in ((0, .55), (-.25, .4)): put(mesh([(-.035, -.95, 0), (.035, -.95, 0), (.02, -.95, L), (-.02, -.95, L)], [(0, 1, 2, 3)], P('#14141c', .5), False), (0, 0, 7.85), 1, (0, a, 0), parent=g)
    bt = [ball(P(c, .25, coat=1), nu=40, nv=26, fn=lambda v, a, b: Vector((v.x, v.y, v.z * 1.2 * (1 + (.12 if v.z < 0 else 0))))) for c in ('#e3174e', '#ffc93a', '#19a8d8', '#b06ff0', '#f4f4f8')]; line = P('#d9d9e6', .5)
    for i, (x, y, z) in enumerate(((2.8, 3, 1.95), (3.25, 3.4, 2.5), (2.4, 3.5, 2.6), (2.95, 3.7, 3.1))): a = 2.4 if x > 0 else -2.36; X = a + (x - (2.8 if x > 0 else -2.75)); Y = y + 1.4; put(bt[i % 5], (X, Y, z), .31)['fixed'] = 1; put(tube(curve([(X, Y, z - .38), ((X + a) / 2, Y, z / 2), (a, 4.5, G)]), .006, line, 5))
    lamp((-2.5, 0, 3), '#ffcf8a', 40, 1); lamp((3, 1, 3.4), '#8fa8ff', 45, 1)

# ---------- camera and rendering ----------
ALL = dict(hills=hills, beach=beach, sea=undersea, space=space, sweets=sweets, forest=forest, easter=easter, halloween=halloween, bonfire=bonfire, christmas=christmas, newyear=newyear)
for name in NAMES:
    bpy.ops.wm.read_factory_settings(use_empty=True); data = bpy.data; R.seed(7); FOG = H = None; ALL[name](); tuck(H)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; c = sc.cycles; c.device = 'CPU'; c.samples = int(SPP); c.use_denoising = True; c.use_adaptive_sampling = True; c.adaptive_threshold = .03; c.max_bounces = 6; c.transparent_max_bounces = 24; c.sample_clamp_indirect = 6; c.caustics_reflective = c.caustics_refractive = False
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1620, 1080, int(SCALE); day = name in ('hills', 'beach', 'sea', 'sweets', 'forest', 'easter'); sc.view_settings.view_transform = 'Khronos PBR Neutral' if day else 'AgX'
    sc.view_settings.exposure = dict(hills=-.1, beach=-.25, sea=-.1, space=.55, sweets=-.3, forest=.05, easter=-.1, halloween=1.1, bonfire=1.2, christmas=.85, newyear=.6)[name]; sc.view_settings.gamma = 1.0
    try: sc.view_settings.look = 'AgX - Punchy'
    except Exception: pass
    cam = data.cameras.new('c'); o = data.objects.new('c', cam); sc.collection.objects.link(o); sc.camera = o; o.location = (0, -8.584, 2.166); o.rotation_euler = (Vector((0, 0, .95)) - o.location).to_track_quat('-Z', 'Y').to_euler()
    cam.sensor_fit = 'VERTICAL'; cam.angle = radians(30); cam.clip_end = 400; cam.dof.use_dof = True; cam.dof.focus_distance = 9; cam.dof.aperture_fstop = cam.lens / 1000 / .11
    sc.render.filepath = f'{OUT}/{name}.png'; bpy.ops.render.render(write_still=True)
    cam.type = 'PANO'; cam.panorama_type = 'EQUIRECTANGULAR'; cam.dof.use_dof = False; o.location = (0, 0, .9); o.rotation_euler = (pi / 2, 0, 0); sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 256, 100; c.samples = 24; sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'; sc.view_settings.exposure = 0
    sc.render.filepath = f'{OUT}/{name}-light.png'; bpy.ops.render.render(write_still=True); print('DONE', name, flush=True)
