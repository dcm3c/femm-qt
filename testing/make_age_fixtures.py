"""Generate small sliding-band (AGE) / periodic test models (our own geometry,
in the style of 2horseAGE: two bare AGE arcs with no radial segments across
the gap).

Sector machine of span S degrees: rotor 5..10, gap arcs at r=10 (inner) and
r=10.5 (outer), stator 10.5..20; anti-periodic radial sides (one segment per
side per property); A=0 on the r=5 and r=20 arcs.

  age_sector.fem    S=90, one copy       -> must mesh, one AGE in the .pbc
  age_twocopy.fem   S=90, two copies (second shifted +50 in y) sharing every
                    property             -> must be refused (non-concentric AGE)
  age_span100.fem   S=100, one copy      -> must be refused (100 deg cannot tile 360)
  pbc_foursegs.fem  two copies sharing the anti-periodic properties, each copy
                    with its OWN air-gap property (the model you get after
                    fixing age_twocopy as its error message says)
                                         -> must be refused (4 segments on one
                                            periodic property)
  pbc_oneseg.fem    one copy, the stator's second side left without its
                    anti-periodic property -> must be refused (1 segment)
"""
import math
import sys

out = sys.argv[1]

HDR = """[Format]      =  4.0
[Frequency]   =  0
[Precision]   =  1e-08
[MinAngle]    =  30
[DoSmartMesh] =  1
[Depth]       =  1
[LengthUnits] =  millimeters
[ProblemType] =  planar
[Coordinates] =  cartesian
[ACSolver]    =  0
[PrevType]    =  0
[PrevSoln]    =  ""
[Comment]     =  "{comment}"
[PointProps]   = 0
"""


def bdry(name, typ):
    return f"""  <BeginBdry>
    <BdryName> = "{name}"
    <BdryType> = {typ}
    <A_0> = 0
    <A_1> = 0
    <A_2> = 0
    <Phi> = 0
    <c0> = 0
    <c0i> = 0
    <c1> = 0
    <c1i> = 0
    <Mu_ssd> = 0
    <Sigma_ssd> = 0
    <innerangle> = 0
    <outerangle> = 0
  <EndBdry>
"""


def block(name, mu):
    return f"""  <BeginBlock>
    <BlockName> = "{name}"
    <Mu_x> = {mu}
    <Mu_y> = {mu}
    <H_c> = 0
    <H_cAngle> = 0
    <J_re> = 0
    <J_im> = 0
    <Sigma> = 0
    <d_lam> = 0
    <Phi_h> = 0
    <Phi_hx> = 0
    <Phi_hy> = 0
    <LamType> = 0
    <LamFill> = 1
    <NStrands> = 0
    <WireD> = 0
    <BHPoints> = 0
  <EndBlock>
"""


RADII = [5, 10, 10.5, 20]


def write(fn, S, yoffs, comment, own_age=False, drop_stator_side=False):
    # boundary properties: name -> (1-based index, BdryType)
    props = [("A0", 0), ("apbcR", 5), ("apbcS", 5)]
    n_age = len(yoffs) if own_age else 1
    props += [(f"AGE{k}" if own_age else "AGE", 7) for k in range(n_age)]
    idx = {name: i + 1 for i, (name, _) in enumerate(props)}

    pts, segs, arcs, labels = [], [], [], []
    for c, yo in enumerate(yoffs):
        base = len(pts)
        for ang in (0.0, S):
            a = math.radians(ang)
            for r in RADII:
                pts.append((r * math.cos(a), r * math.sin(a) + yo))
        ix = lambda s, k: base + s * len(RADII) + k   # radius k on side s
        age = idx[f"AGE{c}"] if own_age else idx["AGE"]
        for s in (0, 1):
            segs.append((ix(s, 0), ix(s, 1), idx["apbcR"]))                 # rotor side
            stator = 0 if (drop_stator_side and s == 1) else idx["apbcS"]
            segs.append((ix(s, 2), ix(s, 3), stator))                       # stator side
        arcs.append((ix(0, 0), ix(1, 0), S, idx["A0"]))    # r=5
        arcs.append((ix(0, 1), ix(1, 1), S, age))          # r=10, inner gap arc
        arcs.append((ix(0, 2), ix(1, 2), S, age))          # r=10.5, outer gap arc
        arcs.append((ix(0, 3), ix(1, 3), S, idx["A0"]))    # r=20
        h = math.radians(S / 2)
        labels.append((7.5 * math.cos(h), 7.5 * math.sin(h) + yo, 2, 0.5))  # rotor iron
        labels.append((15 * math.cos(h), 15 * math.sin(h) + yo, 1, 1.0))    # stator air

    s = HDR.format(comment=comment)
    s += f"[BdryProps]   = {len(props)}\n" + "".join(bdry(n, t) for n, t in props)
    s += "[BlockProps]  = 2\n" + block("Air", 1) + block("Iron", 1000)
    s += "[CircuitProps]  = 0\n"
    s += f"[NumPoints] = {len(pts)}\n" + "".join(f"{x:.17g}\t{y:.17g}\t0\t0\n" for x, y in pts)
    s += f"[NumSegments] = {len(segs)}\n" + "".join(f"{a}\t{b}\t-1\t{m}\t0\t0\n" for a, b, m in segs)
    s += f"[NumArcSegments] = {len(arcs)}\n" + "".join(
        f"{a}\t{b}\t{ang}\t1\t{m}\t0\t0\n" for a, b, ang, m in arcs)
    s += "[NumHoles] = 0\n"
    s += f"[NumBlockLabels] = {len(labels)}\n" + "".join(
        f"{x:.17g}\t{y:.17g}\t{mat}\t{ar}\t0\t0\t0\t1\t0\n" for x, y, mat, ar in labels)
    open(f"{out}/{fn}", "w", newline="\r\n").write(s)


write("age_sector.fem", 90, [0], "AGE sector, well formed: must mesh")
write("age_twocopy.fem", 90, [0, 50], "two copies sharing one AGE property: must be refused")
write("age_span100.fem", 100, [0], "AGE spanning 100 degrees cannot tile a circle: must be refused")
write("pbc_foursegs.fem", 90, [0, 50],
      "two copies sharing the anti-periodic properties (4 segments each): must be refused",
      own_age=True)
write("pbc_oneseg.fem", 90, [0],
      "anti-periodic property on one segment only: must be refused",
      drop_stator_side=True)
print("written")
