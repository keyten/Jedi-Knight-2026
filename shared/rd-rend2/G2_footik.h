/*
===========================================================================
Foot IK for Ghoul2 characters (r_footIK, r_footIKLock).

Pure math on 3x4 row-major affine matrices (the mdxaBone_t layout,
p' = M[:,0..2] p + M[:,3]): no renderer types, so tools/footik_test can
compile it alone.

The renderer (tr_ghoul2.cpp) traces the ground under each animated ankle once
per rendered frame and turns it into model-space targets; while the bone cache
evaluates a leg it calls SolveTwoBone on the animated hip, knee and ankle and
left-multiplies the thigh, calf and foot matrices with the returned rigid
corrections, so every child (twist bones, the foot mesh) follows.
===========================================================================
*/

#pragma once

#include <math.h>

namespace g2ik
{

inline float Dot( const float a[3], const float b[3] )
{
	return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

inline void Cross( const float a[3], const float b[3], float out[3] )
{
	const float x = a[1] * b[2] - a[2] * b[1];
	const float y = a[2] * b[0] - a[0] * b[2];
	const float z = a[0] * b[1] - a[1] * b[0];
	out[0] = x; out[1] = y; out[2] = z;
}

inline float Length( const float a[3] )
{
	return sqrtf(Dot(a, a));
}

inline float Normalize( float a[3] )
{
	const float l = Length(a);
	if ( l > 1e-12f )
	{
		const float inv = 1.0f / l;
		a[0] *= inv; a[1] *= inv; a[2] *= inv;
	}
	return l;
}

inline void Sub( const float a[3], const float b[3], float out[3] )
{
	out[0] = a[0] - b[0]; out[1] = a[1] - b[1]; out[2] = a[2] - b[2];
}

inline void Mad( const float a[3], const float b[3], float s, float out[3] )
{
	out[0] = a[0] + b[0] * s; out[1] = a[1] + b[1] * s; out[2] = a[2] + b[2] * s;
}

inline void Identity33( float R[3][3] )
{
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 3; j++ )
			R[i][j] = (i == j) ? 1.0f : 0.0f;
}

inline void Identity34( float M[3][4] )
{
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 4; j++ )
			M[i][j] = (i == j) ? 1.0f : 0.0f;
}

inline void Mul33( const float A[3][3], const float B[3][3], float out[3][3] )
{
	float t[3][3];
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 3; j++ )
			t[i][j] = A[i][0] * B[0][j] + A[i][1] * B[1][j] + A[i][2] * B[2][j];
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 3; j++ )
			out[i][j] = t[i][j];
}

inline void Transpose33( const float A[3][3], float out[3][3] )
{
	float t[3][3];
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 3; j++ )
			t[i][j] = A[j][i];
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 3; j++ )
			out[i][j] = t[i][j];
}

inline void Apply33( const float R[3][3], const float v[3], float out[3] )
{
	const float x = R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2];
	const float y = R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2];
	const float z = R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2];
	out[0] = x; out[1] = y; out[2] = z;
}

// p' = M p (affine)
inline void Point34( const float M[3][4], const float p[3], float out[3] )
{
	const float x = M[0][0] * p[0] + M[0][1] * p[1] + M[0][2] * p[2] + M[0][3];
	const float y = M[1][0] * p[0] + M[1][1] * p[1] + M[1][2] * p[2] + M[1][3];
	const float z = M[2][0] * p[0] + M[2][1] * p[1] + M[2][2] * p[2] + M[2][3];
	out[0] = x; out[1] = y; out[2] = z;
}

// direction (no translation)
inline void Dir34( const float M[3][4], const float v[3], float out[3] )
{
	const float x = M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2];
	const float y = M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2];
	const float z = M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2];
	out[0] = x; out[1] = y; out[2] = z;
}

// out = A B (affine), out may alias A or B
inline void Mul34( const float A[3][4], const float B[3][4], float out[3][4] )
{
	float t[3][4];
	for ( int i = 0; i < 3; i++ )
	{
		for ( int j = 0; j < 4; j++ )
		{
			t[i][j] = A[i][0] * B[0][j] + A[i][1] * B[1][j] + A[i][2] * B[2][j];
		}
		t[i][3] += A[i][3];
	}
	for ( int i = 0; i < 3; i++ )
		for ( int j = 0; j < 4; j++ )
			out[i][j] = t[i][j];
}

// x -> R (x - from) + to
inline void RigidAbout( const float R[3][3], const float from[3], const float to[3], float out[3][4] )
{
	float Rf[3];
	Apply33(R, from, Rf);
	for ( int i = 0; i < 3; i++ )
	{
		out[i][0] = R[i][0];
		out[i][1] = R[i][1];
		out[i][2] = R[i][2];
		out[i][3] = to[i] - Rf[i];
	}
}

// rotation about unit axis k by angle (Rodrigues)
inline void AxisAngle( const float k[3], float angle, float R[3][3] )
{
	const float c = cosf(angle), s = sinf(angle), t = 1.0f - c;
	R[0][0] = t * k[0] * k[0] + c;
	R[0][1] = t * k[0] * k[1] - s * k[2];
	R[0][2] = t * k[0] * k[2] + s * k[1];
	R[1][0] = t * k[1] * k[0] + s * k[2];
	R[1][1] = t * k[1] * k[1] + c;
	R[1][2] = t * k[1] * k[2] - s * k[0];
	R[2][0] = t * k[2] * k[0] - s * k[1];
	R[2][1] = t * k[2] * k[1] + s * k[0];
	R[2][2] = t * k[2] * k[2] + c;
}

// any unit vector perpendicular to unit v
inline void AnyPerpendicular( const float v[3], float out[3] )
{
	const float ax[3] = { 1.0f, 0.0f, 0.0f };
	const float ay[3] = { 0.0f, 1.0f, 0.0f };
	Cross(v, fabsf(v[0]) < 0.8f ? ax : ay, out);
	Normalize(out);
}

// shortest-arc rotation taking unit u onto unit v, scaled to `fraction` of
// the angle and capped at maxAngle radians
inline void RotBetween( const float u[3], const float v[3], float R[3][3],
	float fraction = 1.0f, float maxAngle = 3.2f )
{
	float axis[3];
	Cross(u, v, axis);
	const float s = Length(axis);
	const float c = Dot(u, v);
	float angle = atan2f(s, c);
	if ( angle < 1e-6f )
	{
		Identity33(R);
		return;
	}
	if ( s < 1e-6f )
	{
		AnyPerpendicular(u, axis);
	}
	else
	{
		axis[0] /= s; axis[1] /= s; axis[2] /= s;
	}
	if ( angle > maxAngle )
	{
		angle = maxAngle;
	}
	AxisAngle(axis, angle * fraction, R);
}

/*
Two-bone IK. H, K, A: hip, knee and ankle pivots; T: wanted ankle; poleHint:
bend direction used when the leg is straight (the knee's own offset from the
hip-ankle line wins otherwise, so the bend plane keeps its twist).

Returns G1 (rotation about the hip) and G2 (rotation about the new knee):
	thigh' = G1 thigh, calf' = G2 G1 calf
and the ankle the legs reach (T moved into reach), in Aout.
*/
inline void SolveTwoBone( const float H[3], const float K[3], const float A[3], const float T[3],
	const float poleHint[3], float G1[3][4], float G2[3][4], float Aout[3] )
{
	Identity34(G1);
	Identity34(G2);
	Aout[0] = A[0]; Aout[1] = A[1]; Aout[2] = A[2];

	float hk[3], ka[3], ha[3], ht[3];
	Sub(K, H, hk);
	Sub(A, K, ka);
	Sub(A, H, ha);
	Sub(T, H, ht);
	const float a = Length(hk);
	const float b = Length(ka);
	float c = Length(ht);
	if ( a < 1e-3f || b < 1e-3f || c < 1e-4f )
	{
		return;
	}

	float d[3] = { ht[0] / c, ht[1] / c, ht[2] / c };
	const float cMin = fabsf(a - b) + 0.01f * (a + b);
	const float cMax = (a + b) * 0.9995f;
	if ( c < cMin ) c = cMin;
	if ( c > cMax ) c = cMax;

	// bend plane: the knee's current offset from the hip-ankle line
	float d0[3] = { ha[0], ha[1], ha[2] };
	if ( Normalize(d0) < 1e-4f )
	{
		d0[0] = d[0]; d0[1] = d[1]; d0[2] = d[2];
	}
	float pole[3];
	Mad(hk, d0, -Dot(hk, d0), pole);
	if ( Length(pole) < 0.02f * a )
	{
		pole[0] = poleHint[0]; pole[1] = poleHint[1]; pole[2] = poleHint[2];
	}
	Mad(pole, d, -Dot(pole, d), pole);
	if ( Normalize(pole) < 1e-4f )
	{
		AnyPerpendicular(d, pole);
	}

	const float x = (a * a - b * b + c * c) / (2.0f * c);
	const float y = sqrtf(fmaxf(a * a - x * x, 0.0f));
	float K2[3], T2[3];
	for ( int i = 0; i < 3; i++ )
	{
		K2[i] = H[i] + d[i] * x + pole[i] * y;
		T2[i] = H[i] + d[i] * c;
	}

	// hip: the thigh onto the new knee
	float u[3] = { hk[0], hk[1], hk[2] }, v[3];
	Normalize(u);
	Sub(K2, H, v);
	Normalize(v);
	float R1[3][3];
	RotBetween(u, v, R1);
	RigidAbout(R1, H, H, G1);

	// knee: the rotated calf onto the target
	float calf[3], want[3];
	Apply33(R1, ka, calf);
	Normalize(calf);
	Sub(T2, K2, want);
	Normalize(want);
	float R2[3][3];
	RotBetween(calf, want, R2);
	RigidAbout(R2, K2, K2, G2);

	// the ankle the chain actually reaches
	float G21[3][4];
	Mul34(G2, G1, G21);
	Point34(G21, A, Aout);
}

inline float Smoothstep( float e0, float e1, float x )
{
	float t = (x - e0) / (e1 - e0);
	t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
	return t * t * (3.0f - 2.0f * t);
}

// frame-rate independent exponential approach
inline float Approach( float x, float target, float rate, float dt )
{
	return target + (x - target) * expf(-rate * dt);
}

} // namespace g2ik
