"""Numerical per-frame Python expressions. No Python globals, eval or exec."""
import ast
import math
import operator
import re


class ColabOneTimelineError(ValueError):
    def __init__(self, line, detail):
        self.line = line
        self.detail = detail
        super().__init__(f"{line}: {detail}")


def _number(value, low=-10000, high=10000):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError
    return value


def _vec(value, low=-40, high=40):
    if not isinstance(value, tuple) or len(value) != 3:
        raise ValueError
    return tuple(_number(x, low, high) for x in value)


def _op(fn, a, b):
    if isinstance(a, tuple) or isinstance(b, tuple):
        aa = a if isinstance(a, tuple) else (a,) * 3
        bb = b if isinstance(b, tuple) else (b,) * 3
        return tuple(_number(fn(_number(x), _number(y))) for x, y in zip(aa, bb))
    return _number(fn(_number(a), _number(b)))


def _mix(a, b, u):
    return _op(operator.add, a, _op(operator.mul, _op(operator.sub, b, a), _number(u)))


def _clamp(x, a, b):
    return min(_number(b), max(_number(a), _number(x)))


def _ease(t, a, b):
    u = _clamp((_number(t) - _number(a)) / (_number(b) - a), 0, 1)
    return u * u * (3 - 2 * u)


_math = {
    "sin": math.sin, "cos": math.cos, "sqrt": math.sqrt,
    "min": lambda a, b: min(_number(a), _number(b)),
    "max": lambda a, b: max(_number(a), _number(b)),
    "abs": abs, "ease": _ease, "mix": _mix, "clamp": _clamp,
}
_ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv}
_commands = {"actor", "camera", "box", "ball", "rod", "touch"}
_inputs = {"t", "duration", "start", "end", "pi"}


def _expr(node, env, depth=0):
    if depth > 32:
        raise ValueError
    def read(child):
        return _expr(child, env, depth + 1)
    if isinstance(node, ast.Constant):
        return _number(node.value)
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.Tuple):
        return _vec(tuple(read(x) for x in node.elts), -10000, 10000)
    if isinstance(node, ast.Subscript):
        value = read(node.value)
        index = read(node.slice)
        if not isinstance(value, tuple) or type(index) is not int or not 0 <= index < 3:
            raise ValueError
        return value[index]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _op(operator.mul, -1 if isinstance(node.op, ast.USub) else 1, read(node.operand))
    if isinstance(node, ast.BinOp):
        return _op(_ops[type(node.op)], read(node.left), read(node.right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        result = _math[node.func.id](*(read(arg) for arg in node.args))
        return _vec(result, -10000, 10000) if isinstance(result, tuple) else _number(result)
    raise ValueError


def _actor(i, root, yaw, *, right=None, left=None, right_foot=None, left_foot=None,
           lean=0, nod=0, turn=0, twist=0, crouch=0, right_grip=1, left_grip=1,
           right_curl=None, left_curl=None):
    if type(i) is not int:
        raise ValueError
    return (i, _vec(root), _number(yaw), *(_vec(pt) if pt is not None else None
            for pt in (right, left, right_foot, left_foot)),
            _number(lean, -90, 90), _number(nod, -90, 90),
            _number(turn, -150, 150), _number(twist, -135, 135),
            _number(crouch, 0, .55), _number(right_grip, 0, 1), _number(left_grip, 0, 1),
            *(_number(value, 0, 1) if value is not None else None
              for value in (right_curl, left_curl)))


def _camera(eye, target, lens, roll=0):
    if math.dist(_vec(eye), _vec(target)) < .1:
        raise ValueError
    return eye, target, _number(lens, 8, 300), _number(roll)


def _solid(center, size, color, rotation=(0, 0, 0)):
    return _vec(center), _vec(size, .001, 80), _vec(color, 0, 1), _vec(rotation, -10000, 10000)


def _rod(a, b, diameter, color):
    return _vec(a), _vec(b), _number(diameter, .001, 5), _vec(color, 0, 1)


def _contact_target(call, count, env):
    # Declarations use a fixed instant. Never accept a moving sample time,
    # arbitrary target strings or references to a non-existent performer.
    def hand(actor, side):
        if type(actor) is not int or not 1 <= actor <= count or side not in ("left", "right"):
            raise ValueError
        return (actor, -1 if side == "right" else 1)

    if call.keywords or len(call.args) not in (4, 5):
        raise ValueError
    if not all(isinstance(a, ast.Constant) for a in call.args[:-1]):
        raise ValueError
    actor, side, *target = (a.value for a in call.args[:-1])
    source = hand(actor, side)
    if len(target) == 2:
        other = hand(*target)
        if source == other:
            raise ValueError
    else:
        other = target[0]
        if not isinstance(other, str):
            raise ValueError
    fixed = {k: env[k] for k in ("duration", "start", "end")}
    at = _number(_expr(call.args[-1], fixed), 0, fixed["duration"])
    return min(1 + round(at * 24), fixed["duration"] * 24), source, other


def _screen_rule(call, env):
    if call.keywords or len(call.args) not in (4, 5) or not all(
            isinstance(arg, ast.Constant) and type(arg.value) is str for arg in call.args[:3]):
        raise ValueError
    a, b, side = (arg.value for arg in call.args[:3])
    if a == b or side not in ("left", "right", "above", "below"):
        raise ValueError
    fixed = {k: env[k] for k in ("duration", "start", "end")}
    times = [_number(_expr(node, fixed), 0, fixed["duration"]) for node in call.args[3:]]
    if times[0] > times[-1]:
        raise ValueError
    frame = [min(round(t * 24), fixed["duration"] * 24 - 1) for t in times]
    return a, b, side, frame[0], frame[-1]


def _screen_center(shape, camera):
    """Project the prop origin onto the 32 mm vertical film plane.

    Same basis as Blender's -Z track, Y up, followed by local camera roll.
    Distance is per prop. Comparing only world X fails on reverse angles.
    """
    kind, data = shape
    point = _mix(data[0], data[1], .5) if kind == "rod" else data[0]
    eye, target, lens, roll = camera
    d = math.dist(eye, target)
    x, y, z = ((t - e) / d for e, t in zip(eye, target))
    h = math.hypot(x, y)
    dx, dy, dz = (v - e for v, e in zip(point, eye))
    depth = x*dx + y*dy + z*dz
    if not .1 < depth < 1000:
        return None
    if h:
        across = (y*dx - x*dy) / h
        up = h*dz - z*(x*dx + y*dy) / h
    else:
        across, up = -z*dx, dy
    c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    return ((c*across + s*up)*lens/depth, (c*up - s*across)*lens/depth)


def _check_screen(frames, rules, portrait):
    # Only the declared centers and interval are constrained. An object may
    # be intentionally occluded or off screen at other times.
    half_width = 16 * (9/16 if portrait else 16/9)
    sides = {"left": (0, -1, "左"), "right": (0, 1, "右"),
             "above": (1, 1, "上"), "below": (1, -1, "下")}
    for line, (a, b, side, first, last) in rules:
        axis, sign, label = sides[side]
        if a not in frames[0][1] or b not in frames[0][1]:
            raise ColabOneTimelineError(line, "构图检查需要本镜已绘制的两件道具或部件")
        for index in range(first, last + 1):
            _, props, camera = frames[index]
            pos = []
            for name in (a, b):
                center = _screen_center(props[name], camera)
                if center is None or abs(center[0]) > half_width or abs(center[1]) > 16:
                    raise ColabOneTimelineError(line, f"第 {index+1} 帧 {name} 的中心不在画内")
                pos.append(center[axis])
            if sign * (pos[0] - pos[1]) < .05:
                raise ColabOneTimelineError(
                    line, f"第 {index+1} 帧 {a} 应在 {b} 的画面{label}方，请核对道具和相机")


def colabone_timeline(plan, contacts=None):
    """Parse once. Validate all frames and work bounds before touching scene data."""
    source = plan["script"]
    if (not isinstance(source, str) or len(source.encode("utf-8")) > 16000
            or len(source.splitlines()) > 256 or "\x00" in source):
        raise ColabOneTimelineError(0, "脚本过长或无效")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as err:
        raise ColabOneTimelineError(getattr(err, "lineno", 0) or 0, "请检查语法") from None
    if sum(1 for _ in ast.walk(tree)) > 3200:
        raise ColabOneTimelineError(0, "表达式过多")
    count, seconds = plan["count"], plan["seconds"]
    frames, checks, screen_rules = [], [], []
    for f in range(seconds * 24):
        env = dict(t=f/24, duration=seconds, start=seconds*plan["start"]/100,
                   end=seconds*plan["end"]/100, pi=math.pi)
        actors, props, view = {}, {}, None
        for stmt in tree.body:
            try:
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    name = stmt.targets[0].id
                    if (not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,47}", name)
                            or name in _inputs or name in _math or name in _commands):
                        raise ValueError
                    env[name] = _expr(stmt.value, env)
                    continue
                if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                    raise ValueError
                call = stmt.value
                if not isinstance(call.func, ast.Name):
                    raise ValueError
                kind = call.func.id
                if kind == "screen":
                    if f == 0:
                        if len(screen_rules) >= 24:
                            raise ColabOneTimelineError(stmt.lineno, "每镜最多指定 24 个构图检查")
                        screen_rules.append((stmt.lineno, _screen_rule(call, env)))
                    continue
                if kind not in _commands:
                    raise ValueError
                if kind == "touch":
                    if f == 0:
                        if len(checks) >= 24:
                            raise ColabOneTimelineError(stmt.lineno, "每镜最多指定 24 个接触点")
                        checks.append((stmt.lineno, _contact_target(call, count, env)))
                    continue
                kwargs = {kw.arg: _expr(kw.value, env) for kw in call.keywords}
                if None in kwargs or len(kwargs) != len(call.keywords):
                    raise ValueError
                if kind in ("camera", "actor"):
                    args = [_expr(x, env) for x in call.args]
                    if kind == "camera":
                        if view is not None:
                            raise ValueError
                        view = _camera(*args, **kwargs)
                    else:
                        pose = _actor(*args, **kwargs)
                        if not 1 <= pose[0] <= count or pose[0] in actors:
                            raise ValueError
                        actors[pose[0]] = pose
                else:
                    tag = call.args[0]
                    if not isinstance(tag, ast.Constant) or not isinstance(tag.value, str):
                        raise ValueError
                    name = tag.value
                    if (not re.fullmatch("[A-Za-z][A-Za-z0-9_ -]{0,39}", name)
                            or name in props or len(props) >= 32):
                        raise ValueError
                    args = [_expr(x, env) for x in call.args[1:]]
                    data = (_rod if kind == "rod" else _solid)(*args, **kwargs)
                    if f and data[-1 if kind == "rod" else 2] != frames[0][1][name][1][-1 if kind == "rod" else 2]:
                        raise ValueError
                    props[name] = (kind, data)
            except (ValueError, KeyError, TypeError, ArithmeticError, IndexError):
                raise ColabOneTimelineError(stmt.lineno, "只允许指定的数值表达式、有效坐标与场景函数") from None
        if len(actors) != count or view is None:
            raise ColabOneTimelineError(0, "请为每个角色及相机各编写一次调用")
        frames.append((actors, props, view))
    for line, check in checks:
        other = check[2]
        if isinstance(other, str) and other not in frames[0][1]:
            raise ColabOneTimelineError(line, "接触检查需要本镜已绘制的道具")
    _check_screen(frames, screen_rules, plan.get("portrait", True))
    if contacts is not None:
        contacts.extend(check for _, check in checks)
    return frames
