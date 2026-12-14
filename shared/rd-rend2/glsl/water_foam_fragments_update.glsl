/*[Vertex]*/
// One transform-feedback record per launch site. Once in flight, the site
// is only a slot index. The record owns its position, velocity and lifetime.
in vec4 attr_Position;
in vec4 attr_Color;
in vec4 attr_TexCoord0;
out vec4 var_Position; // xyz, remaining seconds
out vec4 var_Velocity; // xyz, total lifetime
out vec4 var_Impact; // radius, seed, lit density, crest direction in flight, seconds afloat or -3 for rolling foam

uniform sampler2D u_WaterInteractionMap;
uniform sampler2D u_WaterFlowField;
uniform vec4 u_WaterFoamInteractionRect;
uniform vec4 u_WaterFoamFragments[17];
// [7..16] wet contact XY, pressure radius, current packet drive
// [0] dt, time, first vertex, reset
// [1] impact origin XY, length and width of the launch footprint
// [2] fall outflow XY and transverse direction XY
// [3] receiving pool origin XY and inverse extent XY
// [4] base height plane dx, dy, intercept, interaction height scale
// [5] uniform flow XY, flow field speed, light from the receiving pool
// [6] interaction cell size XY, impact energy, launch columns

const float FOAM_GRAVITY = 158.0;

float FoamRandom(uint bits)
{
	bits = (bits ^ (bits >> 16u)) * 73244475u;
	bits = (bits ^ (bits >> 16u)) * 73244475u;
	return float((bits ^ (bits >> 16u)) & 0xffffffu) / 16777216.0;
}

vec2 FoamBodyUV(vec2 point)
{
	return (point - u_WaterFoamFragments[3].xy) * u_WaterFoamFragments[3].zw;
}

vec4 FoamWaterAt(vec2 uv)
{
	if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec4(0.0);
	return textureLod(u_WaterInteractionMap, u_WaterFoamInteractionRect.xy + uv * u_WaterFoamInteractionRect.zw, 0.0);
}

vec2 FoamFlowAt(vec2 uv)
{
	if (u_WaterFoamFragments[5].z > 0.0)
		return textureLod(u_WaterFlowField, uv, 0.0).rg * u_WaterFoamFragments[5].z;
	return u_WaterFoamFragments[5].xy;
}

float FoamWaterHeight(vec2 point, float disturbance)
{
	return dot(u_WaterFoamFragments[4].xyz, vec3(point, 1.0)) + disturbance * u_WaterFoamFragments[4].w;
}

void main()
{
	gl_Position = vec4(0, 0, 0, 1);
	var_Position = vec4(0.0);
	var_Velocity = vec4(0.0);
	var_Impact = vec4(0.0);
	float dt = u_WaterFoamFragments[0].x;
	float now = u_WaterFoamFragments[0].y;
	float impact = u_WaterFoamFragments[6].z;
	if (impact <= 0.0) return;

	if (u_WaterFoamFragments[0].w < 0.5 && attr_Position.w > dt)
	{
		vec3 position = attr_Position.xyz;
		vec3 velocity = attr_Color.xyz;
		vec4 foam = attr_TexCoord0;
		bool roller = foam.w < -2.5;
		bool afloat = foam.w > 0.0;
		vec2 sampledFlow = FoamFlowAt(FoamBodyUV(position.xy));
		velocity.xy = mix(velocity.xy, sampledFlow, 1.0 - exp(-(roller ? 1.65 : (afloat ? 12.0 : 2.5)) * dt));
		if (!afloat && !roller) velocity.z -= FOAM_GRAVITY * dt;
		position += velocity * dt;
		vec4 water = FoamWaterAt(FoamBodyUV(position.xy));
		if (water.a < 0.5) return;
		float waterline = FoamWaterHeight(position.xy, water.r) + 0.35;
		if (roller)
		{
			// Entrained air rolls up at impact, then folds back into the film.
			float progress = 1.0 - (attr_Position.w - dt) / attr_Color.w;
			position.z = waterline + foam.x * (0.27 * sin(3.14159 * progress) - 0.08);
		}
		else if (afloat || (velocity.z <= 0.0 && position.z <= waterline))
		{
			position.z = waterline;
			velocity.z = 0.0;
			foam.w = max(foam.w, 0.0) + dt;
			if (foam.w > 0.46) return;
		}
		var_Position = vec4(position, attr_Position.w - dt);
		var_Velocity = vec4(velocity, attr_Color.w);
		var_Impact = foam;
		return;
	}

	// Stagger short, jittered probes across the footprint. A failed probe
	// stays empty, including ripples with no compression along the crest.
	uint id = uint(gl_VertexID);
	float phase = 0.19 * FoamRandom(id + 21u);
	float pulse = floor((now + phase) * 6.0);
	if (pulse == floor((now + phase - dt) * 6.0)) return;
	uint seed = id * 873427u + uint(max(pulse, 0.0)) * 102277u;
	int columns = int(u_WaterFoamFragments[6].w);
	int localID = gl_VertexID - int(u_WaterFoamFragments[0].z);
	vec2 cell = vec2(localID % columns, localID / columns);
	vec2 jitter = vec2(FoamRandom(seed + 1u), FoamRandom(seed + 29u));
	vec2 footprint = (cell + mix(vec2(0.12), vec2(0.88), jitter)) / vec2(float(columns), 10.0);
	vec4 directions = u_WaterFoamFragments[2];
	vec4 emitter = u_WaterFoamFragments[1];
	vec2 position = emitter.xy + directions.xy * (footprint.x * emitter.z) +
		directions.zw * ((footprint.y - 0.5) * emitter.w);
	vec4 lane = u_WaterFoamFragments[7 + localID / columns];
	bool curtain = lane.z > 0.0;
	if (curtain)
	{
		// Reserve half the existing slots for aerated water riding the
		// interface. These never take a ballistic trajectory.
		if (localID % columns < columns / 2)
		{
			if (lane.w <= 0.0) return;
			position = lane.xy + directions.xy * (lane.z * mix(0.12, 0.42, jitter.x)) +
				directions.zw * ((jitter.y - 0.5) * emitter.w);
			vec2 contactUV = FoamBodyUV(position);
			vec4 contact = FoamWaterAt(contactUV);
			if (contact.a < 0.5) return;
			float drive = min(1.0, lane.w);
			float size = clamp(lane.z * 0.53, 15.0, 25.0) * mix(0.77, 1.30, drive);
			float life = mix(0.52, 0.93, FoamRandom(seed + 8u));
			vec2 push = directions.xy * (42.0 + drive * 48.0) + FoamFlowAt(contactUV) * 0.42;
			var_Position = vec4(position, FoamWaterHeight(position, contact.r), life);
			var_Velocity = vec4(push, 0.0, life);
			var_Impact = vec4(size, FoamRandom(seed + 4u), u_WaterFoamFragments[5].w, -3.0);
			return;
		}
		if (lane.w < 0.14) return;
		position = lane.xy + directions.xy * (lane.z * mix(0.30, 0.88, 2.0 * footprint.x - 1.0)) +
			directions.zw * ((jitter.y - 0.5) * emitter.w);
	}
	vec2 uv = FoamBodyUV(position);
	vec4 rect = u_WaterFoamInteractionRect;
	WaterBreaker breaker = SampleWaterBreaker(u_WaterInteractionMap, rect.xy + uv * rect.zw, rect,
		u_WaterFoamFragments[6].xy);
	float energy = breaker.strength * breaker.convergence;
	if (curtain)
	{
		// The descending packet must have displaced water at the toe.
		// A reflected crest downstream cannot re-launch a fragment.
		energy = min(lane.w, 1.0) * breaker.strength;
		if (energy < 0.10 || FoamRandom(seed + 72u) > impact * sqrt(energy)) return;
	}
	else if (energy < 0.27 || FoamRandom(seed + 72u) > impact * mix(0.13, 0.38, smoothstep(0.27, 0.85, energy))) return;
	position += breaker.crestOffset;
	uv = FoamBodyUV(position);
	vec4 water = FoamWaterAt(uv);
	if (water.a < 0.5) return;

	vec2 flow = FoamFlowAt(uv);
	vec2 tangent = breaker.tangent;
	float spread = (FoamRandom(seed + 53u) - 0.5) * 40.0;
	vec2 launch = flow + directions.xy * mix(17.0, 43.0, energy) + tangent * spread;
	float radius = mix(5.6, 9.8, FoamRandom(seed + 36u)) * mix(0.78, 1.10, energy);
	float lift = mix(36.0, 63.0, 0.52 * energy + 0.48 * FoamRandom(seed + 17u));
	if (curtain)
	{
		launch = flow * 0.45 + directions.xy * (38.0 + 32.0 * energy) + tangent * spread * 0.55;
		lift = 26.0 + 31.0 * energy;
		radius *= 1.35;
	}
	float lifetime = 2.0 * lift / FOAM_GRAVITY + mix(0.32, 0.50, FoamRandom(seed + 14u));
	float crestTurn = atan(tangent.y, tangent.x) / 6.2831853;
	var_Position = vec4(position, FoamWaterHeight(position, water.r) + 0.8, lifetime);
	var_Velocity = vec4(launch, lift, lifetime);
	var_Impact = vec4(radius, FoamRandom(seed + 4u), u_WaterFoamFragments[5].w, -1.0 - fract(crestTurn + 1.0));
}
