// Offline checks for shared/rd-rend2/G2_footik.h (r_footIK two-bone solver).
//   g++ -O2 -std=c++11 -I../../shared/rd-rend2 footik_test.cpp -o footik_test && ./footik_test
#include "G2_footik.h"

#include <stdio.h>
#include <stdlib.h>

using namespace g2ik;

static int failures = 0;

static void Check( bool ok, const char *what, int iter )
{
	if ( !ok )
	{
		if ( failures < 20 )
			printf("FAIL %s (case %d)\n", what, iter);
		failures++;
	}
}

static float Rand( float lo, float hi )
{
	return lo + (hi - lo) * (rand() / (float)RAND_MAX);
}

static float Dist( const float a[3], const float b[3] )
{
	float d[3];
	Sub(a, b, d);
	return Length(d);
}

int main()
{
	srand(1234);

	// _humanoid bind pivots of the left leg, bent a little at the knee
	for ( int iter = 0; iter < 20000; iter++ )
	{
		float H[3] = { 3.6f, -0.2f, 35.6f };
		float K[3] = { 7.4f + Rand(-1, 1), -2.0f + Rand(-3, 1), 21.4f };
		float A[3] = { 11.2f + Rand(-1, 1), 1.8f + Rand(-1, 2), 7.5f };
		const float pole[3] = { 0.0f, -1.0f, 0.0f };

		float T[3] = { A[0] + Rand(-6, 6), A[1] + Rand(-6, 6), A[2] + Rand(-18, 18) };
		float G1[3][4], G2[3][4], G21[3][4], Aout[3];
		SolveTwoBone(H, K, A, T, pole, G1, G2, Aout);
		Mul34(G2, G1, G21);

		float H2[3], K2[3], A2[3];
		Point34(G1, H, H2);
		Point34(G1, K, K2);
		Point34(G21, A, A2);

		const float a = Dist(K, H), b = Dist(A, K);
		Check(Dist(H2, H) < 1e-3f, "hip stays", iter);
		Check(fabsf(Dist(K2, H2) - a) < 1e-3f, "thigh length", iter);
		Check(fabsf(Dist(A2, K2) - b) < 1e-3f, "calf length", iter);
		Check(Dist(A2, Aout) < 1e-3f, "Aout is the chain's ankle", iter);

		const float c = Dist(T, H);
		if ( c < (a + b) * 0.999f && c > fabsf(a - b) + 0.02f * (a + b) )
		{
			Check(Dist(A2, T) < 2e-3f, "reaches target", iter);
		}
		else
		{
			// out of reach: on the hip-target line
			float ht[3], ha[3], cr[3];
			Sub(T, H, ht);
			Sub(A2, H, ha);
			Normalize(ht);
			Normalize(ha);
			Cross(ht, ha, cr);
			Check(Length(cr) < 2e-3f && Dot(ht, ha) > 0.0f, "unreachable: points at target", iter);
		}

		// the knee stays on its side (forward, -y here)
		float d[3], kOff[3];
		Sub(Aout, H2, d);
		Normalize(d);
		Sub(K2, H2, kOff);
		Mad(kOff, d, -Dot(kOff, d), kOff);
		float kOff0[3], d0[3];
		Sub(A, H, d0);
		Normalize(d0);
		Sub(K, H, kOff0);
		Mad(kOff0, d0, -Dot(kOff0, d0), kOff0);
		if ( Length(kOff0) > 0.5f && Length(kOff) > 0.5f )
		{
			Check(Dot(kOff, kOff0) > 0.0f, "knee keeps its bend side", iter);
		}
	}

	// straight leg: the pole hint decides where the knee goes
	{
		float H[3] = { 0, 0, 36 }, K[3] = { 0, 0, 22 }, A[3] = { 0, 0, 8 };
		const float pole[3] = { 0, -1, 0 };
		float T[3] = { 0, 0, 16 };
		float G1[3][4], G2[3][4], Aout[3], K2[3];
		SolveTwoBone(H, K, A, T, pole, G1, G2, Aout);
		Point34(G1, K, K2);
		Check(K2[1] < -1.0f, "straight leg bends toward the pole", 0);
		Check(Dist(Aout, T) < 1e-3f, "straight leg reaches", 0);
	}

	// RotBetween / AxisAngle sanity
	for ( int iter = 0; iter < 1000; iter++ )
	{
		float u[3] = { Rand(-1, 1), Rand(-1, 1), Rand(-1, 1) };
		float v[3] = { Rand(-1, 1), Rand(-1, 1), Rand(-1, 1) };
		Normalize(u);
		Normalize(v);
		float R[3][3], w[3];
		RotBetween(u, v, R);
		Apply33(R, u, w);
		Check(Dist(w, v) < 1e-4f, "RotBetween maps u to v", iter);
	}

	printf(failures ? "%d failures\n" : "all footik tests passed\n", failures);
	return failures ? 1 : 0;
}
