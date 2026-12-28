action = plan["action"]
sign = 1 if plan["side"] == "left" else -1
gap = plan["gap"] / 100
travel = plan["travel"] / 100
camera = plan["camera"]
move = plan["move"] / 100


setting = plan["setting"]
block("Backdrop", (0, 5, 3.5), (40, .14, 8), white)
if setting == "hall":
    block("Sill", (0, 4.7, .68), (32, .38, .09), stone)
    block("Base", (0, 4.8, .32), (32, .24, .64), stone)
    for i in range(-12, 13):
        block("Window", (i * 1.25 + .47, 4.77, 3.3), (.065, .16, 5.25), stone)
    for x in (-2.55, 2.55):
        block("Pier", (x, 3.36, 3), (.28, .48, 6), stone)
        block("Seat", (x, 1.7, .41), (2.95, .54, .09), stone)
        block("Backrest", (x, 1.92, .69), (2.95, .1, .31), stone)
        for offset in (-1.1, 1.1):
            block("Support", (x + offset, 1.7, .19), (.09, .44, .38), gray)
elif setting == "room":
    block("Door", (-1.4, 4.8, 1.22), (1.35, .16, 2.44), stone)
    block("Panel", (1.15, 4.8, 1.51), (2, .14, 1.2), stone)
    block("Baseboard", (0, 4.8, .05), (26, .2, .1), gray)
elif setting == "street":
    for i in range(-12, 13):
        block("Street", (1.2*i, 3.6, 0), (1.1, 1.4, 3 + (i % 4)), stone)
        block("Mark", (1.2*i, -1.3, .004), (.58, .076, .005), white)

prop = group("Prop")
width, depth, height = {
    "box": (.27, .18, .135), "parcel": (.24, .16, .14),
    "cup": (.095, .095, .145), "envelope": (.235, .103, .019), "phone": (.155, .078, .019)
}[plan["prop"]]
if action in ("handoff", "place", "draw"):
    if plan["prop"] == "cup":
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=width / 2, depth=height)
        cup = bpy.context.object
        cup.parent = prop
        cup.data.materials.append(accent)
    else:
        block("Object", (0, 0, 0), (width, depth, height), accent, prop)
    if plan["prop"] == "box":
        block("Lid", (0, 0, height * .36), (width + .008, depth + .008, .036), accent, prop)
        block("Tie", (0, 0, .002), (.024, depth + .012, height + .004), ribbon, prop)
        for side in (-1, 1):
            mesh("Bow", (.063, .027, .019), ribbon, (.027*side, 0, height / 2 + .01), prop)
carried = [(item, "ball" if item.name.startswith("Bow") else "box")
           for item in prop.children]
if action == "place":
    table = block("Table", (sign*.28, -.24, .76), (.52, .50, .05), stone)
    carried.append((table, "box"))
    block("Pedestal", (sign*.28, -.24, .365), (.075, .075, .73), gray)

lead = plan["lead"]
partner = plan["partner"]
extras = [i for i in range(1, n + 1) if i not in (lead, partner)]


def position(i, t):
    if i in extras:
        return Vector(((-1 if extras.index(i) == 0 else 1) * (gap/2 + .44), .69, 0))
    first = i == lead
    d = sign if first else -sign
    x = -d*gap/2 if n > 1 else 0
    y = 0
    if action == "place":
        x = sign * (-.22 if first else .83)
    elif action in ("walk", "cross"):
        path = ease(t, .05, .94)
        if action == "cross" and n > 1:
            x = d * (gap + travel) * (path - .5)
            y = -.32 if first else .32
        else:
            x += sign * travel * (path - .5)
            y = 0 if first else .22
    elif action in ("impact", "kick", "protect", "embrace"):
        contact = {"kick": .94, "impact": .54, "protect": .47, "embrace": .32}[action]
        dist = max(gap, contact) + travel
        approach = ease(t, .02, a)
        x = -d * (dist + (contact - dist)*approach) / 2
        if action in ("impact", "kick"):
            x += sign * (.10 if first else .52) * ease(t, a, min(.98, b + .19))
        elif action == "protect":
            x += sign*.24*ease(t, a, b)
            y = (-.12 if first else .12)*ease(t, a, b)
    elif action == "handoff":
        x -= d * travel * (1-ease(t, 0, a*.77)) / 2
    return Vector((x, y, 0))


def object_center(t):
    if action == "handoff":
        give, take = ease(t, a*.12, a*.87), ease(t, b+.06*(1-b), .99)
        start_x = position(lead, t).x + sign*.32
        end_x = position(partner, t).x - sign*.31
        x = start_x*(1-give) + end_x*take
        z = 1.055 + .134*give - .107*take + .026*math.sin(math.pi*(give+take))
    elif action == "place":
        place = ease(t, .08, a)
        x = position(lead, t).x + sign*(.28+.18*place)
        z = 1.07 + (.785+height/2-1.07)*place
    else:
        draw = ease(t, a, b)
        x = position(lead, t).x + sign*(.105 + .36*draw)
        z = .91 + .28*draw
    return Vector((x, -.212, z))


class Actor(Mannequin):
    def __init__(self, i):
        super().__init__(i, sign if i == lead or action == "walk" else -sign)

    def animate(self, t, center):
        i, d = self.i, self.d
        first = i == lead
        pos = position(i, t)
        key(self.base, "location", pos)
        contact = ease(t, .08, a)
        exit_ = ease(t, b, .94)
        effect = ease(t, a, b)
        active = i not in extras
        crouch = contact * (1 - exit_) if action == "dodge" and active else 0
        lean = .04 * math.sin(t*math.pi)
        look = 0
        hold = 0
        if active:
            if action == "handoff":
                hold = 1-exit_ if first else ease(t, .53*a, a)
                lean = .11*contact*(1-exit_)
                look = (.30 if first else .46)*ease(t, .03 if first else .14, a)*(1-.6*exit_ if first else 1)
            elif action in ("embrace", "protect"):
                hold = ease(t, .22*a, a)
                lean = .07*hold
            elif action in ("kick", "impact"):
                lean = (-.19 if first and action=="kick" else .18)*contact*(1-exit_) if first else -.32*effect*(1-exit_)
                hold = contact*(1-exit_) if first else effect*(1-exit_)
            elif action in ("place", "draw") and first:
                hold = 1-exit_ if action == "place" else ease(t, .1*a, a)
                lean = (.45 if action == "place" else .07)*contact*(1-exit_)
                look = .43*hold
        lean += .64*crouch
        hip = Vector((-d*.178*crouch, 0, .929-.385*crouch))
        key(self.hip, "location", hip)
        pose(self.body, hip, d*lean)
        up = Vector((d*math.sin(lean), 0, math.cos(lean)))
        key(self.head, "location", hip + .615*up)
        turn = -.94*ease(t, a, b)*d if action=="turn" and first else 0
        key(self.head, "rotation_euler", (0, d*(look+.22*lean), turn))
        for side, (thigh, shin, knee, shoe, arm, sleeve, elbow, print_) in self.limbs.items():
            # Keep the planted foot in world space while the other leg swings.
            strides = max(2, math.ceil(max(travel+gap, 1.2)/.34))
            phase = t*strides/2 + (.5 if side==1 else 0)
            step = math.floor(phase)
            portion = phase - step
            def plant(k):
                u = ((k-(.5 if side==1 else 0))+.25)*2/strides
                return position(i, min(1,max(0,u)))
            previous, after = plant(step), plant(step+1)
            blend = ease(portion,.50,1)
            offset = (previous.lerp(after, blend) - pos)/self.size
            offset.x = min(.32, max(-.32, offset.x))
            lift = min(.092, (after-previous).length*.25)*math.sin(math.pi*blend)
            offset.z += lift
            if action == "kick" and first and side==-1:
                strike = ease(t, .17*a, a)*(1-effect)
                offset.x += sign*.77*strike
                offset.z += .72*strike
            ankle = Vector((side*d*.094,side*.106,.082))+offset
            upper = hip+Vector((0,side*.102,0))
            middle = joint(upper,ankle,.431,.425,Vector((d,0,.04)))
            segment(thigh,upper,middle)
            segment(shin,middle,ankle)
            key(knee,"location",middle)
            toe = ankle+Vector((.053*d,0,-.026))
            key(shoe,"location",toe)
            key(print_,"location",(toe.x,toe.y,.004))
            key(print_,"scale",(1,1,1) if offset.z<.022 else (0,0,0))
            shoulder = hip + .47*up + Vector((0,side*.194,0))
            free = shoulder + Vector((d*.08-offset.x*.74,side*.055,-.56+.29*crouch))
            grip = 0
            if side==-1 and active and (action=="handoff" or first and action in ("draw","place")):
                grip = hold
                # Leave room for opposed fingertips. Two centred palms would
                # interlock under the load and lever one hand through its base.
                reach = max(.104*self.size, width*.39) if action=="handoff" else width*.29
                target = (center-pos+Vector((-d*reach,0,-height/2-.022*self.size)))/self.size
                if action=="place":
                    target.z += .058
                    target.y -= .22
                free = free.lerp(target,grip)
                free.z -= .065*math.sin(grip*math.pi)
            elif action in ("embrace","protect","impact","kick") and active:
                reach = .51 if action in ("embrace","protect") else (.42 if action=="impact" and first else .25)
                free = free.lerp(shoulder+Vector((d*reach,side*.065,-.08+side*.04)),hold)
                grip = hold
            self.hands.append(ColabOneHand(self, side, shoulder, free, grip))


players = [Actor(i) for i in range(1, n+1)]
# Keep focal length and the framing envelope stable through blocking changes.
extent = max(abs(position(i,u).x) for i in range(1,n+1) for u in (0,a,b,1))
if camera == "track":
    extent = max(abs(position(i,u).x - position(lead,u).x * move)
                 for i in range(1,n+1) for u in (0,a,b,1))
if camera == "pan":
    extent += .34*move
if action == "cross":
    extent += .23
base = {"wide":3.18,"full":2.42,"medium":1.64,"close":.98}[plan["framing"]]
if plan["framing"] != "close":
    base = max(base,(2*extent+.59)/ratio)
    if action == "cross" or camera == "arc":
        base += .42
for frame in range(1,scene.frame_end+1):
    t = (frame-1)/(scene.frame_end-1)
    center = object_center(t)
    key(prop,"location",center)
    for player in players:
        player.animate(t,center)
    obstacles = [colabone_obstacle(item, kind, center)
                 for item, kind in carried]
    pose_arms(players, obstacles)
    progress = ease(t,0,1)
    field = base
    target = Vector((0,0,{"wide":.94,"full":.94,"medium":1.25,"close":1.40}[plan["framing"]]))
    theta = 0
    if camera in ("push","pull"):
        field *= 1 + .34*move*(1-progress if camera=="push" else progress)
    elif camera=="track":
        target.x = position(lead,t).x * move
    elif camera=="arc":
        theta = sign*move*(progress-.5)*1.17
    elif camera=="pan":
        target.x = sign*move*.68*(progress-.5)
    if plan["framing"]=="close":
        target.x += center.x if action in ("handoff","place","draw") else position(lead,t).x
        if action in ("handoff","place","draw"):
            target.z = center.z
    at = Vector((0,0,1.18)) + Vector((math.sin(theta),-math.cos(theta),0))*field*1.5
    if camera=="track":
        at.x += target.x
    key(cam,"location",at)
    key(cam,"rotation_euler",(target-at).to_track_quat("-Z","Y").to_euler())
finish()
