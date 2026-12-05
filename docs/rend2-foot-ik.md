# Foot IK for Ghoul2 characters (`r_footIK`)

Characters stand on stairs, ledges and slopes with both feet on the ground,
and a planted foot lies along the surface. Optional foot locking stops feet
sliding while the character moves. Everything is in the renderer
(`shared/rd-rend2/tr_ghoul2.cpp`, math in `G2_footik.h`); the engine, cgame
and game are unchanged. Works in SP and MP.

| cvar | default | meaning |
|---|---|---|
| `r_footIK` | 0 | 0 off, 1 on (every `_humanoid` skeleton: player, NPCs) |
| `r_footIKLock` | 0 | 1: a planted foot sticks to its spot until the animation lifts it |
| `r_footIKMaxStep` | 18 | largest height difference a foot follows, up or down (units) |
| `r_footIKAlign` | 35 | largest tilt of a planted foot onto a slope (degrees, 0 = level feet) |
| `r_footIKLockSlide` | 12 | a held foot lets go when the animated foot is this far away |
| `r_footIKDebug` | 0 | prints ground, lift, pelvis drop and locks twice a second per character |
| `r_footIKCompare` | 0 | 2 = the feet as animated without vid_restart (no split screen) |

## How it works

1. **Prepare** (once per rendered frame, `RB_TransformBones`, where the
   model's world matrix is known):
   - a 24x24 box swept down from the origin finds what the body stands on
     (the highest ground under it, like player movement). All heights are
     relative to it, because the animation puts the feet there on flat
     ground (players and NPCs have their origin at the bbox centre);
   - a ray under each animated ankle (from the last traversal) gives the
     ground height and normal there;
   - per foot offset = ground below the support (negative), or ground above
     it minus what the animation already lifts the foot;
   - the pelvis drops by the lowest offset, the other foot is raised by the
     difference, all smoothed over time; the weight fades out when no foot
     is near the support (jumping, falling) or the model is not upright;
   - a planted foot (sole within 2–8 units of the ground) tilts onto the
     ground normal, up to `r_footIKAlign`, and its ankle rises so the tilted
     sole stays on the slope;
   - `r_footIKLock`: when the animated sole is within 3 units of the ground
     the foot's world position is held; it lets go when the animation lifts
     the foot or the held spot is `r_footIKLockSlide` units from the animated
     one, and blends back.
2. **Apply** (every skeleton traversal: render, bolts, G2 collision, so the
   saber in the hand stays in the hand): the pelvis matrix is moved; when
   the bone cache evaluates a thigh it also evaluates the calf and foot,
   solves the two-bone chain (knee keeps its bend plane; straight legs bend
   forward, the GLA faces -y), left-multiplies the three matrices with rigid
   corrections and marks them done, so twist bones and the mesh follow.

Bones: `pelvis`, `l/rfemurYZ` (hip), `l/rtibia` (knee), `l/rtalus` (ankle;
the foot has no toe bone). Other skeletons and ragdolls are left alone.

Ground traces: SP `SV_Trace` with `CONTENTS_SOLID` (world and movers, not
bodies); MP `CM_BoxTrace` on the world only.

## Tests

`tools/footik_test/footik_test.cpp`: the two-bone solver keeps bone lengths,
reaches reachable targets, points at unreachable ones, keeps the knee on its
side and bends a straight leg toward the pole.
