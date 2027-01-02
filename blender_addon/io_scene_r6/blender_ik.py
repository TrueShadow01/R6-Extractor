"""Optional Blender IK controls for an imported R6 body"""
import math
import bpy

def create_operator_ik(objects):
    objects = tuple(objects)
    parts = ("Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot")
    suffixes = [
        "_" + side + part
        for side in ("Left", "Right")
        for part in parts
    ]
    arms = [
        obj for obj in objects
        if obj.type == "ARMATURE" and all(any(b.name.endswith(s) for b in obj.data.bones) for s in suffixes)
    ]
    if len(arms) != 1:
        raise RuntimeError("IK requires exactly 1 supported body armature")

    arm = arms[0]
    if bpy.context.mode != "OBJECT" or arm.data.users != 1:
        raise RuntimeError("IK requires Object Mode and an unshared armature")
    if arm.get("r6_experimental_ik"):
        raise RuntimeError("This body already has R6 IK controls")

    anchors = [b for b in arm.data.bones if b.name.endswith("_LeftArm")]
    if len(anchors) != 1:
        raise RuntimeError("IK requires 1 primary left arm")

    prefix = anchors[0].name.split("_join_", 1)[0] + "_join_"

    def find(part):
        matches = [
            b for b in arm.data.bones
            if b.name.startswith(prefix) and b.name.endswith("_" + part)
        ]
        if len(matches) != 1:
            raise RuntimeError("Missing or ambiguous bone: " + part)
        return matches[0]

    chains = []
    for side in ("Left", "Right"):
        for parts in (("Arm", "ForeArm", "Hand"), ("UpLeg", "Leg", "Foot")):
            bones = [find(side + part) for part in parts]
            for bone, child in zip(bones, bones[1:]):
                if child.parent != bone:
                    raise RuntimeError("Incorrect hierarchy: " + child.name)

                direction = child.head_local - bone.head_local
                if direction.length < 0.000001 or ((bone.tail_local - bone.head_local).normalized().dot(direction.normalized()) < 0.999):
                    raise RuntimeError("Reimport using TEMPERANCE bone orientation")
            chains.append([b.name for b in bones])

    helper_links = _body_helper_links(arm, prefix, objects)

    if any(arm.pose.bones[end].constraints for _, _, end in chains):
        raise RuntimeError("Hand or foot constraints already exist")

    bpy.context.view_layer.update()
    poles = {}

    for upper, lower, end in chains:
        joint = "Elbow" if end.endswith("Hand") else "Knee"
        side = "Left" if end.endswith(("_LeftHand", "_LeftFoot")) else "Right"
        start, middle, tip = [
            arm.matrix_world @ arm.pose.bones[name].head
            for name in (upper, lower, end)
        ]
        axis = tip - start
        if axis.length < 0.001:
            raise RuntimeError(f"Collapsed {side} {joint} chain")

        bend = middle - (start + axis * ((middle - start).dot(axis) / axis.length_squared))
        if bend.length < 0.002:
            raise RuntimeError(f"{joint} too straight to derive a pole: {side}")

        length = (middle - start).length + (tip - middle).length
        distance = length * (0.55 if joint == "Elbow" else 0.75)
        poles[end] = joint, side, middle + bend.normalized() * distance

    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    lengths = {b.name: b.length for b in arm.data.bones}
    helper_pose = {
        name: arm.pose.bones[name].matrix.copy()
        for name in helper_links
    }
    created_objects, created_constraints = [], []
    arm_axes = {}

    def empty(name, position, shape):
        obj = bpy.data.objects.new(name, None)
        bpy.context.collection.objects.link(obj)
        created_objects.append(obj)
        obj.empty_display_type = shape
        obj.empty_display_size = 0.06
        obj.show_in_front = True
        obj.delta_location = position
        return obj

    def constraint(bone, kind, name):
        item = bone.constraints.new(kind)
        created_constraints.append((bone, item))
        item.name = name
        return item

    def add_body_controls():
        try:
            chain = [
                arm.pose.bones[find(part).name]
                for part in ("Hips", "Spine", "Spine1", "Spine2")
            ]
        except RuntimeError as error:
            print(f"Skipping R6 body controls: {error}")
            return

        if any(b.constraints for b in chain) or any(child.parent != parent for parent, child in zip(chain, chain[1:])):
            print("Skipping R6 body controls: unsupported or constrained spine")
            return

        hips, *spine = chain
        initial = [b.matrix.copy() for b in chain]

        pelvis = empty("R6_Pelvis_" + arm.name, (0, 0, 0), "CIRCLE")
        pelvis.empty_display_size = 0.24
        pelvis.delta_location = arm.matrix_world @ hips.head
        pelvis.lock_scale = (True, True, True)

        torso = empty("R6_Torso_" + arm.name, (0, 0, 0), "CIRCLE")
        torso.parent = pelvis
        torso.empty_display_size = 0.26
        torso.delta_location = (
            arm.matrix_world @ spine[-1].head
        ) - pelvis.delta_location
        torso.lock_location = torso.lock_scale = (True, True, True)

        location = constraint(hips, "COPY_LOCATION", "R6 pelvis location")
        location.target = pelvis

        rotation = constraint(hips, "COPY_ROTATION", "R6 pelvis rotation")
        rotation.target = pelvis
        rotation.mix_mode = "BEFORE"

        # Share the torso rotation in pelvis space, independent of bone roll
        for segment in spine:
            bend = constraint(segment, "COPY_ROTATION", "R6 torso bend")
            bend.target = torso
            bend.target_space = "LOCAL"
            bend.owner_space = "CUSTOM"
            bend.space_object = pelvis
            bend.mix_mode = "BEFORE"
            bend.influence = 1.0 / len(spine)

        bpy.context.view_layer.update()

        if any(abs(b.matrix[r][c] - old[r][c]) > 0.0001 for b, old in zip(chain, initial) for r in range(3) for c in range(4)):
            raise RuntimeError("Body controls changed the starting pose")

    try:
        for obj in selected:
            obj.select_set(False)
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm

        bpy.ops.object.mode_set(mode="EDIT")
        for name, parent in helper_links.items():
            bone = arm.data.edit_bones[name]
            bone.use_connect = False
            bone.parent = arm.data.edit_bones[parent]
        for b in arm.data.edit_bones:
            if b.parent is None:
                b.length = min(b.length, 0.04)

        for upper, lower, end in chains:
            for name, child in ((upper, lower), (lower, end)):
                b = arm.data.edit_bones[name]
                joint = arm.data.edit_bones[child].head.copy()
                original = (b.tail.copy(), b.roll)
                b.length = (joint - b.head).length

                # A length change alone can leave the IK tip off the next joint
                if end.endswith("Hand") and (b.tail - joint).length > 0.0001:
                    arm_axes[name] = original
                    z_axis = b.z_axis.copy()
                    b.tail = joint
                    b.align_roll(z_axis)

        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()

        for name, old in helper_pose.items():
            current = arm.pose.bones[name].matrix

            if max(abs(current[r][c] - old[r][c]) for r in range(4) for c in range(4)) > 0.0001:
                raise RuntimeError("Helper parenting changed the pose: " + name)

        for upper, lower, end in chains:
            bone = arm.pose.bones[end]
            target = empty("R6_IK_" + arm.name + "_" + end.rsplit("_", 1)[-1], arm.matrix_world @ bone.head, "CUBE")
            bpy.context.view_layer.update()

            ik = constraint(bone, "IK", "R6 experimental IK")
            ik.target = target
            # With use_tail disabled, solve only the 2 bones above the hand or foot
            ik.chain_count = 2
            ik.use_tail = ik.use_stretch = ik.use_rotation = False

        bpy.context.view_layer.update()

        for upper, lower, end in chains:
            bones = [arm.pose.bones[name] for name in (upper, lower, end)]
            joint, side, position = poles[end]
            ik = bones[2].constraints["R6 experimental IK"]
            reference = [b.matrix.copy() for b in bones]
            ik.pole_target = empty(f"R6_{joint}Pole_{side}_{arm.name}", position, "SPHERE")

            if joint == "Knee" and bones[0].parent is not None:
                # Follow the hip from outside the IK chain
                hip = arm.matrix_world @ bones[0].head
                axis = ik.target.matrix_world.translation - hip

                frame = empty(
                    f"R6_KneeFrame_{side}_{arm.name}",
                    (0, 0, 0),
                    "PLAIN_AXES"
                )
                frame.parent = arm
                frame.parent_type = "BONE"
                frame.parent_bone = bones[0].parent.name
                frame.hide_select = True
                bpy.context.view_layer.update()

                basis = axis.to_track_quat("Y", "Z").to_matrix().to_4x4()
                basis.translation = hip
                frame.matrix_world = basis

                aim = frame.constraints.new("DAMPED_TRACK")
                aim.target = ik.target
                aim.track_axis = "TRACK_Y"
                bpy.context.view_layer.update()

                # Preserve the imported bend and leave location free for manual offsets
                pole = ik.pole_target
                pole.parent = frame
                pole.delta_location = frame.matrix_world.inverted() @ position
                pole.location.zero()
                frame.hide_set(True)
                bpy.context.view_layer.update()

            def score(angle):
                ik.pole_angle = (angle + math.pi) % (2 * math.pi) - math.pi
                bpy.context.view_layer.update()
                return sum(
                    (b.matrix[r][c] - m[r][c]) ** 2
                    for b, m in zip(bones, reference)
                    for r in range(3)
                    for c in range(4)
                )

            # Try the imported bend plane before searching for a roll correction
            best = 0.0
            if score(best) > 1e-10:
                step = 2 * math.pi / 72
                best = min((-math.pi + i * step for i in range(72)), key=score)
                for _ in range(4):
                    best = min((best + step * i / 10 for i in range(-10, 11)), key=score)
                    step /= 10

                if score(best) > 0.0001:
                    raise RuntimeError(f"{joint} calibration failed: {side}")

            tip = bones[2]
            part = "hand" if joint == "Elbow" else "foot"
            old_pose = tip.matrix.copy()
            target = ik.target

            # Keep the imported orientation separate from the user's rotation
            target.delta_rotation_euler = (arm.matrix_world @ old_pose).to_euler(target.rotation_mode)

            rotation = constraint(tip, "COPY_ROTATION", f"R6 {part} rotation")
            rotation.target = target
            rotation.owner_space = rotation.target_space = "WORLD"
            rotation.mix_mode = "REPLACE"

            bpy.context.view_layer.update()
            error = max(
                abs(tip.matrix[r][c] - old_pose[r][c])
                for r in range(4)
                for c in range(4)
            )
            if error > 0.0001:
                raise RuntimeError(f"{part.capitalize()} rotation changed the pose: {side}")

            if joint != "Elbow":
                continue

            # Apply wrist roll only to the primary sleeve bones
            forearm = bones[1]
            if side == "Left":
                twist_fractions = {"F9672918": 1 / 3, "30818F43": 2 / 3}
            else:
                twist_fractions = {"35EABC4C": 1 / 3, "F0F3D174": 2 / 3}

            for helper in forearm.children:
                fraction = twist_fractions.get(helper.bone.get("siegeBoneId"))
                if not fraction or helper.constraints or not helper.name.startswith(prefix):
                    continue

                # Skip changed bind frames and let secondary cuffs inherit the motion
                expected = forearm.head.lerp(tip.head, fraction)
                if (helper.head - expected).length > 0.001:
                    continue
                if helper.y_axis.normalized().dot(forearm.y_axis.normalized()) < 0.999:
                    continue

                twist = constraint(helper, "TRANSFORM", "R6 forearm twist")
                twist.target = arm
                twist.subtarget = tip.name
                twist.target_space = "LOCAL_OWNER_ORIENT"
                twist.owner_space = "LOCAL"
                twist.map_from = twist.map_to = "ROTATION"
                twist.from_rotation_mode = "SWING_TWIST_Y"
                twist.from_min_y_rot = -math.pi
                twist.from_max_y_rot = math.pi
                twist.to_min_y_rot = -math.pi * fraction
                twist.to_max_y_rot = math.pi * fraction

            arm_bone = bones[0]
            shoulder = arm_bone.parent

            if (shoulder is None or not shoulder.name.endswith(f"_{side}Shoulder") or shoulder.parent is None or shoulder.constraints):
                continue

            # Aim along the imported collarbone, even if its tail stops short
            length = (arm_bone.head - shoulder.head).length
            if length < 0.001:
                continue

            initial = arm_bone.head.copy()
            anchor = arm.matrix_world @ (shoulder.head + shoulder.y_axis.normalized() * length)
            control = empty(
                f"R6_Shoulder_{side}_{arm.name}",
                (0, 0, 0),
                "PLAIN_AXES"
            )
            control.parent = arm
            control.parent_type = "BONE"
            control.parent_bone = shoulder.parent.name
            control.lock_rotation = control.lock_scale = (True, True, True)
            bpy.context.view_layer.update()

            # Store the neutral position in chest space so Alt+G resets it
            control.delta_location = control.matrix_world.inverted() @ anchor

            tracking = constraint(shoulder, "DAMPED_TRACK", "R6 shoulder aim")
            tracking.target = control
            tracking.track_axis = "TRACK_Y"
            bpy.context.view_layer.update()

            if (arm_bone.head - initial).length > 0.0001:
                raise RuntimeError(f"Shoulder control changed the pose: {side}")

        add_body_controls()

    except Exception:
        if arm.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        for bone, item in reversed(created_constraints):
            bone.constraints.remove(item)
        for obj in reversed(created_objects):
            bpy.data.objects.remove(obj, do_unlink=True)

        bpy.ops.object.mode_set(mode="EDIT")
        for name in helper_links:
            arm.data.edit_bones[name].parent = None
        for b in arm.data.edit_bones:
            if b.name in arm_axes:
                b.tail, b.roll = arm_axes[b.name]
            else:
                b.length = lengths[b.name]
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()
        raise
    finally:
        arm.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active

    arm.data.display_type = "STICK"
    arm.show_in_front = False
    arm["r6_experimental_ik"] = True
    bpy.context.view_layer.update()
    return arm

def source_parent_map(objects):
    choices = {}

    for obj in objects:
        if obj.type != "ARMATURE":
            continue

        for bone in obj.data.bones:
            stored = bone.get("siegeSkeletonParents")
            if stored is None:
                continue

            for uid, parent in stored.items():
                if parent:
                    choices.setdefault(uid, set()).add(parent)
    if any(len(parents) != 1 for parents in choices.values()):
        raise RuntimeError("Conflicting operator skeleton ancestry")

    parents = {
        uid: next(iter(values))
        for uid, values in choices.items()
    }

    for uid in parents:
        seen = set()
        while uid in parents:
            if uid in seen:
                raise RuntimeError("Cyclic operator skeleton ancestry")
            seen.add(uid)
            uid = parents[uid]
    return parents

def source_parent_target(uid, parents, available):
    seen = set()

    while uid in parents:
        if uid in seen:
            raise RuntimeError("Cyclic operator skeleton ancestry")
        seen.add(uid)
        uid = parents[uid]

        if uid in available:
            return uid
    return None

def _body_helper_links(arm, prefix, objects):
    """Plan missing body links using the imported skeleton ancestry."""
    bones = [b for b in arm.data.bones if b.name.startswith(prefix)]
    roots = [b for b in bones if b.parent is None]
    ends = ("_LeftHand", "_RightHand", "_LeftForeArm", "_RightForeArm")

    arm_parts = {
        b.name.split("_join_", 1)[0]
        for b in arm.data.bones
        if not b.name.startswith(prefix) and b.name.endswith(ends)
    }

    if len(roots) == 1 and not arm_parts:
        return {}

    by_id = {
        b.get("siegeBoneId"): b.name
        for b in bones
    }

    if len(by_id) != len(bones) or not all(by_id) or "FFFFFFFF" in by_id:
        raise RuntimeError("Missing or ambiguous body bone IDs")

    hips = by_id.get("DED10611")

    if hips not in {b.name for b in roots}:
        raise RuntimeError("Missing body Hips root")

    parents = source_parent_map(objects)
    links = {}

    for bone in roots:
        if bone.name == hips:
            continue

        uid = bone["siegeBoneId"]
        target = source_parent_target(uid, parents, by_id)

        # Huntress lacks these 2 paths. Infer them from matching spine chains
        if target is None and uid not in parents and prefix == "part_0000001CA7B4A994_join_" and uid in {"EBC12FA9", "26D16240"} and parents.get("CEFF004B") == "1630ABF4" and "CEFF004B" in by_id:
            target = "CEFF004B"

        if target is None:
            raise RuntimeError("No source parent for body helper " + uid)

        links[bone.name] = by_id[target]

    # helper can point to another helper. Check the combined tree first
    tree = {
        b.name: b.parent.name
        for b in bones
        if b.parent
    }
    tree.update(links)

    for name in links:
        seen = set()

        while name != hips:
            if name in seen or name not in tree:
                raise RuntimeError("Invalid body helper hierarchy: " + name)

            seen.add(name)
            name = tree[name]

    # A separate hand skin can also contain weighted wrist and cuff roots
    for bone in arm.data.bones:
        if bone.parent is not None or bone.name.split("_join_", 1)[0] not in arm_parts:
            continue

        uid = bone.get("siegeBoneId")
        target_id = uid if uid in by_id else source_parent_target(uid, parents, by_id)

        if target_id is None:
            raise RuntimeError("Unresolved arm attachment: " + bone.name)

        target = arm.data.bones[by_id[target_id]]
        suffix = "_" + bone.name.rsplit("_", 1)[-1]

        if bone.name.endswith(ends) and not target.name.endswith(suffix):
            raise RuntimeError("Mismatched arm attachment: " + bone.name)

        if not any(b.name.startswith(prefix) and b.name.endswith(("_LeftForeArm", "_RightForeArm")) for b in (target, *target.parent_recursive)):
            raise RuntimeError("Attachment outside arm chain: " + bone.name)

        if arm.pose.bones[bone.name].constraints:
            raise RuntimeError("Arm attachment already constrained: " + bone.name)

        links[bone.name] = target.name

    return links

def connect_operator_head(body, objects, *, allow_no_head=False):
    """Connect supported head joints by source identity, preserving placement"""
    facial_ids = set("""
        07C159A2 40CDE165 CE744349 347B7E2A 4ED9C94E 75710E2B
        8F7E3348 AEF9053C D427BD67 C66A1DCE 3C6520AD AC172D1E
        5618107D 72586AEA 88575789 FD854A47 2E555B1E D45A667D
        29A684AC 3344C640 C94BFB23 E9031A80 9E149EFB 641BA398
        D8F170CA 22FE4DA9 CC6830DB 36670DB8 A3032C97 590C11F4
    """.split())

    # Include the additional facial joints used by Iana's head rig
    facial_ids.update({
        "484DA6B2", "4F2062AB", "AFF58BB5",
        "55FAB6D6"
    })

    heads = [
        obj for obj in objects
        if obj.type == "ARMATURE" and obj != body
    ]
    if not heads or bpy.context.mode != "OBJECT":
        raise RuntimeError("Head connection requires imported head rigs in Object Mode")
    if body.get("r6_head_connected"):
        raise RuntimeError("Head is already connected")

    by_id = {}
    ambiguous_ids = set()
    for bone in body.data.bones:
        uid = bone.get("siegeBoneId")
        if uid:
            if uid in by_id:
                ambiguous_ids.add(uid)
            by_id[uid] = bone.name

    if ambiguous_ids & {"07C159A2", "1630ABF4"}:
        raise RuntimeError("Ambiguous body Head or Spine 2 Target")

    parents = source_parent_map((body, *heads))
    plans, head_frames, head_sources = [], [], []
    nested_heads = []
    bpy.context.view_layer.update()

    for arm in heads:
        if arm.parent or arm.constraints:
            raise RuntimeError("Head rig already has object parenting or constraints")

        for bone in arm.pose.bones:
            uid = bone.bone.get("siegeBoneId")

            if uid == "07C159A2":
                head_frames.append(arm.matrix_world @ bone.matrix)
                head_sources.append((arm, bone))

            # IK drives the separate Head directly so it inherits the spine only once
            if bone.parent is not None:
                if uid != "07C159A2" or not body.get("r6_experimental_ik"):
                    continue
                if arm.data.users != 1 or bone.bone.use_connect or arm.hide_get():
                    raise RuntimeError("Cannot safely reconnect head: " + bone.name)
                nested_heads.append((arm, bone.name, bone.parent.name))
            if bone.constraints:
                raise RuntimeError("Head joint already has constraints: " + bone.name)

            source_target = source_parent_target(uid, parents, set(by_id) | {"07C159A2"})

            if uid == "07C159A2" or uid in by_id:
                if uid in ambiguous_ids:
                    raise RuntimeError("Ambiguous body target: " + uid)
                target_id = uid
            elif source_target is not None:
                target_id = source_target
            elif uid in facial_ids or bone.bone.get("siegeHeadDescendant") is True:
                target_id = "07C159A2"
            elif uid == "8023796D":
                # Source neck joint's nearest available body ancestor
                target_id = "1630ABF4"
            else:
                raise RuntimeError("Unsupported head joint: " + str(uid))

            plans.append((arm, bone.name, target_id))

    mechanical = allow_no_head and "07C159A2" not in by_id and not head_frames and all(target_id in by_id for _, _, target_id in plans)

    if "07C159A2" not in by_id and not mechanical:
        spine = body.pose.bones[by_id["1630ABF4"]]
        spine_position = (body.matrix_world @ spine.matrix).translation

        candidates = list(zip(head_sources, head_frames))

        aligned = [
            item for item in candidates
            if any(
                b.name.split("_join_", 1)[0] == item[0][1].name.split("_join_", 1)[0]
                and b.bone.get("siegeBoneId") == "1630ABF4"
                and (
                    (item[0][0].matrix_world @ b.matrix).translation - spine_position
                ).length <= 0.0001
                for b in item[0][0].pose.bones
            )
        ]
        if aligned:
            candidates = aligned

        owned = [
            item for item in candidates
            if any(
                b.name.split("_join_", 1)[0] == item[0][1].name.split("_join_", 1)[0]
                and b.get("siegeOwnsHeadSkeleton") is True
                for b in item[0][0].data.bones
            )
        ]
        if owned:
            candidates = owned

        head_frames = [item[1] for item in candidates]

        if not head_frames or any((matrix.translation - head_frames[0].translation).length > 0.0001 for matrix in head_frames[1:]):
            raise RuntimeError("Missing or inconsistent head attachment positions")

    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    created_bone = None
    constraints = []
    originals = [
        (arm, bone.name, arm.matrix_world @ bone.matrix)
        for arm in heads
        for bone in arm.pose.bones
    ]

    detached = []

    def set_head_parent(arm, name, parent):
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm

        try:
            bpy.ops.object.mode_set(mode="EDIT")
            bones = arm.data.edit_bones
            bones[name].parent = bones[parent] if parent else None
        finally:
            if arm.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            arm.select_set(False)

    try:
        if "07C159A2" not in by_id and not mechanical:
            if body.data.users != 1:
                raise RuntimeError("Body armature data is shared")

            # newly created Head becomes the nearest ancestor for some helpers
            available = set(by_id) | {"07C159A2"}
            head_helpers = []

            for bone in body.data.bones[by_id["1630ABF4"]].children:
                uid = bone.get("siegeBoneId")

                if source_parent_target(uid, parents, available) != "07C159A2":
                    continue

                if bone.use_connect or uid in ambiguous_ids:
                    raise RuntimeError("Unsafe head helper: " + bone.name)

                head_helpers.append(bone.name)
                old = body.matrix_world @ body.pose.bones[bone.name].matrix
                originals.append((body, bone.name, old))

            for obj in selected:
                obj.select_set(False)
            body.select_set(True)
            bpy.context.view_layer.objects.active = body

            bpy.ops.object.mode_set(mode="EDIT")
            control = body.data.edit_bones.new("R6_Head")
            created_bone = control.name
            control.matrix = body.matrix_world.inverted() @ head_frames[0]
            control.length = 0.04
            control.parent = body.data.edit_bones[by_id["1630ABF4"]]
            control.use_deform = False
            for name in head_helpers:
                body.data.edit_bones[name].parent = control
            bpy.ops.object.mode_set(mode="OBJECT")

            body.data.bones[created_bone]["siegeBoneId"] = "07C159A2"
            by_id["07C159A2"] = created_bone
            bpy.context.view_layer.update()

        for arm, name, parent in nested_heads:
            detached.append((arm, name, parent))
            set_head_parent(arm, name, None)

        for arm, name, uid in plans:
            bone = arm.pose.bones[name]
            target = body.pose.bones[by_id[uid]]
            item = bone.constraints.new("CHILD_OF")
            constraints.append((bone, item))

            item.name = "R6 body follow"
            item.target = body
            item.subtarget = target.name
            item.owner_space = "WORLD"
            item.target_space = "WORLD"
            item.inverse_matrix = (body.matrix_world @ target.matrix).inverted()
            item.set_inverse_pending = False

        bpy.context.view_layer.update()

        error = max(
            abs((arm.matrix_world @ arm.pose.bones[name].matrix)[r][c] - old[r][c])
            for arm, name, old in originals
            for r in range(4)
            for c in range(4)
        )
        if error > 0.0001:
            raise RuntimeError("Head connection changed the neutral pose")
    except Exception:
        if body.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        for bone, item in reversed(constraints):
            bone.constraints.remove(item)

        for arm, name, parent in reversed(detached):
            set_head_parent(arm, name, parent)

        if created_bone:
            bpy.context.view_layer.objects.active = body
            body.select_set(True)
            bpy.ops.object.mode_set(mode="EDIT")
            for name in head_helpers:
                body.data.edit_bones[name].parent = body.data.edit_bones[by_id["1630ABF4"]]
            body.data.edit_bones.remove(body.data.edit_bones[created_bone])
            bpy.ops.object.mode_set(mode="OBJECT")

        bpy.context.view_layer.update()
        raise
    finally:
        body.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active

    body["r6_head_connected"] = True
    return by_id.get("07C159A2")

def _add_neck_follow(body, head, control, heads, created):
    """Share head translation and twist with compatible neck weights"""
    spine = head.parent
    if spine.bone.get("siegeBoneId") != "1630ABF4":
        return

    primary = None
    for rig in (body, *heads):
        for neck in rig.pose.bones:
            if neck.bone.get("siegeBoneId") not in {"D27C95DF", "8023796D"}:
                continue
            if neck.children:
                continue

            if neck.parent:
                if neck.parent.bone.get("siegeBoneId") != "1630ABF4" or neck.constraints:
                    continue

                if rig != body:
                    # Preserve the pivot of separately fitted neck geometry
                    if primary is not None:
                        copy = neck.constraints.new("COPY_ROTATION")
                        created.append((neck, copy))
                        copy.name = "R6 neck follow"
                        copy.target = body
                        copy.subtarget = primary.name
                        copy.target_space = "LOCAL_OWNER_ORIENT"
                        copy.owner_space = "LOCAL"
                    continue
            else:
                # Avoid applying movement twice to existing neck attachments
                link = neck.constraints.get("R6 body follow")
                if not link or link.target != body or link.subtarget != spine.name:
                    continue

            axis = "Y" if neck.parent else "X"
            start = rig.matrix_world @ neck.head
            direction = control.matrix_world.translation - start
            local_axis = neck.y_axis if neck.parent else neck.x_axis
            forward = rig.matrix_world.to_3x3() @ local_axis

            if forward.normalized().dot(direction.normalized()) < 0.999999:
                continue

            aim = neck.constraints.new("DAMPED_TRACK")
            created.append((neck, aim))
            aim.name = "R6 neck bend"
            aim.target = control
            aim.track_axis = "TRACK_" + axis
            aim.influence = 0.55

            twist = neck.constraints.new("TRANSFORM")
            created.append((neck, twist))
            twist.name = "R6 neck twist"
            twist.target = body
            twist.subtarget = head.name
            twist.target_space = "LOCAL_OWNER_ORIENT"
            twist.owner_space = "LOCAL"
            twist.map_from = twist.map_to = "ROTATION"
            twist.from_rotation_mode = "SWING_TWIST_" + axis
            twist.mix_mode_rot = "AFTER"

            for limit, angle in (("min", -math.pi), ("max", math.pi)):
                setattr(twist, f"from_{limit}_{axis.lower()}_rot", angle)
                setattr(twist, f"to_{limit}_{axis.lower()}_rot", angle * 0.6)

            if rig == body:
                primary = neck

def create_head_control(body, head_name, objects):
    """Add an object-mode head control and shorten head display bones"""
    head = body.pose.bones.get(head_name)
    if bpy.context.mode != "OBJECT" or head is None or head.parent is None:
        raise RuntimeError("A connected Head bone with a parent is required")
    if head.constraints:
        raise RuntimeError("Head already has constraints")

    heads = [
        obj for obj in objects
        if obj.type == "ARMATURE" and obj != body
    ]
    if any(arm.data.users != 1 or any(bone.use_connect for bone in arm.data.bones) for arm in heads):
        raise RuntimeError("Head display cleanup requires unshared, disconnected bones")

    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    saved = [
        (
            arm,
            {bone.name: bone.length for bone in arm.data.bones},
            arm.data.display_type,
            arm.show_in_front,
            arm.hide_get()
        )
        for arm in heads
    ]

    bpy.context.view_layer.update()
    old_pose = head.matrix.copy()
    control = None
    rotation = None
    editing = None
    neck_constraints = []

    try:
        control = bpy.data.objects.new("R6_HeadControl_" + body.name, None)
        bpy.context.collection.objects.link(control)
        control.empty_display_type = "SPHERE"
        control.empty_display_size = 0.12
        control.show_in_front = True
        control.lock_scale = (True, True, True)
        location, orientation, scale = (body.matrix_world @ old_pose).decompose()
        control.delta_location = location
        control.delta_rotation_euler = orientation.to_euler(control.rotation_mode)
        control.scale = scale

        follow = control.constraints.new("CHILD_OF")
        follow.name = "Follow upper body"
        follow.target = body
        follow.subtarget = head.parent.name
        follow.inverse_matrix = (body.matrix_world @ head.parent.matrix).inverted()
        follow.set_inverse_pending = False
        bpy.context.view_layer.update()

        rotation = head.constraints.new("COPY_TRANSFORMS")
        rotation.name = "R6 head control"
        rotation.target = control
        rotation.owner_space = rotation.target_space = "WORLD"
        rotation.mix_mode = "REPLACE"
        bpy.context.view_layer.update()

        error = max(
            abs(head.matrix[r][c] - old_pose[r][c])
            for r in range(4)
            for c in range(4)
        )
        if error > 0.0001:
            raise RuntimeError("Head control changed the starting pose")

        for obj in selected:
            obj.select_set(False)

        for arm in heads:
            editing = arm
            arm.hide_set(False)
            arm.select_set(True)
            bpy.context.view_layer.objects.active = arm

            bpy.ops.object.mode_set(mode="EDIT")
            for bone in arm.data.edit_bones:
                bone.length = min(bone.length, 0.025)
            bpy.ops.object.mode_set(mode="OBJECT")

            arm.select_set(False)
            arm.data.display_type = "STICK"
            arm.show_in_front = False
        _add_neck_follow(body, head, control, heads, neck_constraints)
        bpy.context.view_layer.update()
    except Exception:
        if editing is not None and editing.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        for neck, item in reversed(neck_constraints):
            neck.constraints.remove(item)

        if rotation is not None:
            body.pose.bones[head_name].constraints.remove(rotation)
        if control is not None:
            bpy.data.objects.remove(control, do_unlink=True)

        for arm, lengths, display, front, hidden in saved:
            arm.hide_set(False)
            arm.select_set(True)
            bpy.context.view_layer.objects.active = arm

            bpy.ops.object.mode_set(mode="EDIT")
            for bone in arm.data.edit_bones:
                bone.length = lengths[bone.name]
            bpy.ops.object.mode_set(mode="OBJECT")

            arm.select_set(False)
            arm.data.display_type = display
            arm.show_in_front = front

        raise
    finally:
        for arm, length, display, front, hidden in saved:
            arm.hide_set(hidden)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
        bpy.context.view_layer.update()
    return control