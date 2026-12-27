/*
===========================================================================
Copyright (C) 1999 - 2005, Id Software, Inc.
Copyright (C) 2000 - 2013, Raven Software, Inc.
Copyright (C) 2001 - 2013, Activision, Inc.
Copyright (C) 2013 - 2015, OpenJK contributors

This file is part of the OpenJK source code.

OpenJK is free software; you can redistribute it and/or modify it
under the terms of the GNU General Public License version 2 as
published by the Free Software Foundation.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, see <http://www.gnu.org/licenses/>.
===========================================================================
*/

// cg_consolecmds.c -- text commands typed in at the local console, or
// executed by a key binding

#include "cg_headers.h"

#include "cg_media.h"	//just for cgs....
#include "FxScheduler.h"	// fxplay
#include "cg_camera.h"

void CG_TargetCommand_f( void );
extern qboolean	player_locked;
extern void CMD_CGCam_Disable( void );
void CG_NextInventory_f( void );
void CG_PrevInventory_f( void );
void CG_NextForcePower_f( void );
void CG_PrevForcePower_f( void );

/*
=================
CG_TargetCommand_f

=================
*/
void CG_TargetCommand_f( void ) {
	int		targetNum;
	char	test[4];

	targetNum = CG_CrosshairPlayer();
	if ( targetNum == -1 ) {
		return;
	}

	cgi_Argv( 1, test, 4 );
	cgi_SendClientCommand( va( "gc %i %i", targetNum, atoi( test ) ) );
}

/*
=============
CG_Viewpos_f

Debugging command to print the current position
=============
*/
static void CG_Viewpos_f (void) {
	CG_Printf ("%s (%i %i %i) : %i\n", cgs.mapname, (int)cg.refdef.vieworg[0],
		(int)cg.refdef.vieworg[1], (int)cg.refdef.vieworg[2],
		(int)cg.refdefViewAngles[YAW]);
}

void CG_WriteCam_f (void)
{
	char	text[1024];
	const char	*targetname;
	static	int	numCams;

	numCams++;

	targetname = CG_Argv(1);

	if( !targetname || !targetname[0] )
	{
		targetname = "nameme!";
	}

	CG_Printf( "Camera #%d ('%s') written to: ", numCams, targetname );
	Com_sprintf( text, sizeof(text), "//entity %d\n{\n\"classname\"	\"ref_tag\"\n\"targetname\"	\"%s\"\n\"origin\" \"%i %i %i\"\n\"angles\" \"%i %i %i\"\n\"fov\" \"%i\"\n}\n", numCams, targetname, (int)cg.refdef.vieworg[0], (int)cg.refdef.vieworg[1], (int)cg.refdef.vieworg[2], (int)cg.refdefViewAngles[0], (int)cg.refdefViewAngles[1], (int)cg.refdefViewAngles[2], cg_fov.integer );
	gi.WriteCam( text );
}

void Lock_Disable ( void )
{
	player_locked = qfalse;
}

extern float cg_zoomFov;	//from cg_view.cpp

void CG_ToggleBinoculars( void )
{
	if ( in_camera || !cg.snap )
	{
		return;
	}

	if ( cg.zoomMode == 0 || cg.zoomMode >= 2 ) // not zoomed or currently zoomed with the disruptor or LA goggles
	{
		if ( (cg.snap->ps.saber[0].Active() && cg.snap->ps.saberInFlight) || cg.snap->ps.stats[STAT_HEALTH] <= 0)
		{//can't select binoculars when throwing saber
			//FIXME: indicate this to the player
			return;
		}

		if ( cg.snap->ps.viewEntity || ( cg_entities[cg.snap->ps.clientNum].currentState.eFlags & ( EF_LOCKED_TO_WEAPON | EF_IN_ATST )))
		{
			// can't zoom when you have a viewEntity or driving an atst or in an emplaced gun
			return;
		}

		cg.zoomMode = 1;
		cg.zoomLocked = qfalse;

		if ( cg.weaponSelect == WP_SABER )
		{
			cg.weaponSelect = WP_NONE;
		}

		if ( cg.snap->ps.batteryCharge )
		{
			// when you have batteries, you can actually zoom in
			cg_zoomFov = 40.0f;
		}
		else if ( cg.overrides.active & CG_OVERRIDE_FOV )
		{
			cg_zoomFov = cg.overrides.fov;
		}
		else
		{
			cg_zoomFov = cg_fov.value;
		}

		cgi_S_StartSound( NULL, cg.snap->ps.clientNum, CHAN_AUTO, cgs.media.zoomStart );
	}
	else
	{
		cg.zoomMode = 0;
		cg.zoomTime = cg.time;
		cgi_S_StartSound( NULL, cg.snap->ps.clientNum, CHAN_AUTO, cgs.media.zoomEnd );

		if( cg.weaponSelect == WP_NONE && cg.snap->ps.stats[STAT_WEAPONS] & ( 1 << WP_SABER ) )
		{
			// FIXME: this is pretty damn ugly but whatever
			cg.weaponSelect = WP_SABER;
		}
	}
}

void CG_ToggleLAGoggles( void )
{
	if ( in_camera || !cg.snap)
	{
		return;
	}

	if ( cg.zoomMode == 0 || cg.zoomMode < 3 ) // not zoomed or currently zoomed with the disruptor or regular binoculars
	{
		if ( (cg.snap->ps.saber[0].Active() && cg.snap->ps.saberInFlight) || cg.snap->ps.stats[STAT_HEALTH] <= 0 )
		{//can't select binoculars when throwing saber
			//FIXME: indicate this to the player
			return;
		}

		if ( cg.snap->ps.viewEntity || ( cg_entities[cg.snap->ps.clientNum].currentState.eFlags & ( EF_LOCKED_TO_WEAPON | EF_IN_ATST )))
		{
			// can't zoom when you have a viewEntity or driving an atst or in an emplaced gun
			return;
		}

		cg.zoomMode = 3;
		cg.zoomLocked = qfalse;
		if ( cg.overrides.active & CG_OVERRIDE_FOV )
		{
			cg_zoomFov = cg.overrides.fov;
		}
		else
		{
			cg_zoomFov = cg_fov.value; // does not zoom!!
		}

		cgi_S_StartSound( NULL, cg.snap->ps.clientNum, CHAN_AUTO, cgs.media.zoomStart );
	}
	else
	{
		cg.zoomMode = 0;
		cg.zoomTime = cg.time;
		cgi_S_StartSound( NULL, cg.snap->ps.clientNum, CHAN_AUTO, cgs.media.zoomEnd );
	}
}

void CG_LoadHud_f( void ) {
	const char *hudSet = cg_hudFiles.string;
	if ( hudSet[0] == '\0' ) {
		hudSet = "ui/jahud.txt";
	}

	//cgi_UI_String_Init();
	//cgi_UI_Menu_Reset();
	CG_LoadMenus( hudSet );
}

/*
fxplay <efx> [distance | muzzle]: developer test of an effect (for example a spot
Light, effects/test/volumetric_spot) at distance (default 0) in front of the
camera, its forward along the view; "muzzle": attached to the player's weapon
muzzle, followed every frame (a bolted spot light turns with it)
*/
extern void FX_ModernImpulse(const vec3_t origin, const vec3_t direction, float radius, float strength, bool forcePush = false);

static void CG_FxPulse_f()
{
    cgi_Cvar_Update(&cg_developer);
    if (!cg_developer.integer || cgi_Argc() != 4) return;
    vec3_t origin;
    VectorMA(cg.refdef.vieworg, atof(CG_Argv(1)), cg.refdef.viewaxis[0], origin);
    FX_ModernImpulse(origin, cg.refdef.viewaxis[0], atof(CG_Argv(2)), atof(CG_Argv(3)));
}

static void CG_FxAudit_f(void)
{
    cgi_Cvar_Update(&cg_developer);
    if (!cg_developer.integer) { CG_Printf("fxaudit needs developer 1\n"); return; }
    if (cgi_Argc() != 2) { CG_Printf("usage: fxaudit <efx file>\n"); return; }
    const std::string canonical = FxPhysical::EffectPath(CG_Argv(1));
    if (canonical.empty()) { CG_Printf("fxaudit: invalid effect path\n"); return; }
    const std::string file = canonical.substr(8, canonical.size() - 12);
    theFxScheduler.AuditPhysicalization(file.c_str());
}

static void CG_FxSources_f(void)
{
    cgi_Cvar_Update(&cg_developer);
    if (!cg_developer.integer) { CG_Printf("fxsources needs developer 1\n"); return; }
    theFxHelper.ReportPhysicalSources();
}

static void CG_FxCamera_f()
{
	cgi_Cvar_Update(&cg_developer);
	if (!cg_developer.integer || (cgi_Argc() != 5 && cgi_Argc() != 6))
	{
		CG_Printf("usage (developer): fxcam x y z yaw [pitch]\n");
		return;
	}
	vec3_t origin, angles = {};
	for (int i = 0; i < 3; ++i) origin[i] = atof(CG_Argv(i + 1));
	angles[YAW] = atof(CG_Argv(4));
	if (cgi_Argc() == 6) angles[PITCH] = atof(CG_Argv(5));
	CGCam_Enable();
	client_camera.info_state = 0;
	client_camera.bar_alpha = client_camera.bar_height = 0;
	CGCam_SetPosition(origin);
	CGCam_SetAngles(angles);
	vec4_t clear = {};
	CGCam_Fade(clear, clear, 0);
	CG_Printf("FX_CAMERA|%.3f %.3f %.3f|yaw=%.3f|pitch=%.3f\n", origin[0], origin[1], origin[2], angles[YAW], angles[PITCH]);
}

static void CG_FxCurve_f()
{
    cgi_Cvar_Update(&cg_developer);
    if (!cg_developer.integer) return;
    if (cgi_Argc() != 3) {
        CG_Printf("usage: fxcurve <size|alpha|intensity> <quoted pairs|reset>\n");
        return;
    }
    const char* names[] = {"size", "alpha", "intensity"};
    int channel = 0;
    while (channel < SFxHelper::PreviewCount && Q_stricmp(CG_Argv(1), names[channel])) ++channel;
    if (channel == SFxHelper::PreviewCount) return;
    auto& curve = theFxHelper.mPreviewCurves[channel];
    if (!Q_stricmp(CG_Argv(2), "reset"))
        curve = {};
    else if (!curve.Parse(CG_Argv(2)))
        CG_Printf("fxcurve: expected increasing normalized age and value pairs\n");
}

static void CG_FxStep_f()
{
    cgi_Cvar_Update(&cg_developer);
    if (!cg_developer.integer || cgi_Argc() != 2) return;
    const int step = atoi(CG_Argv(1));
    if (step < 1 || step > 100) return;
    cgi_Cvar_Set("fx_freeze", "1");
    theFxHelper.mPreviewStep = step;
}

static void CG_FxPlay_f( void )
{
	if ( cgi_Argc() < 2 )
	{
		CG_Printf( "usage: fxplay <efx file> [distance | muzzle] [seed]\n" );
		return;
	}
	cgi_Cvar_Update(&cg_developer);
	if ( !cg_developer.integer )
	{
		CG_Printf( "fxplay needs developer 1\n" );
		return;
	}
	const std::string canonical = FxPhysical::EffectPath(CG_Argv(1));
	if (canonical.empty()) { CG_Printf("fxplay: invalid effect path\n"); return; }
	const std::string relative = canonical.substr(8, canonical.size() - 12);
	const char *file = relative.c_str();
	// A test effect may not have been preloaded by the map or a weapon.
	if (!theFxScheduler.RegisterEffect(file)) { CG_Printf("fxplay: cannot register %s\n", file); return; }
    const uint32_t seed = cgi_Argc() > 3 ? uint32_t(strtoul(CG_Argv(3), nullptr, 10)) : 0;
    FxModern::ScopedRandom random(seed);
    struct PreviewScope {
        explicit PreviewScope(uint32_t seed) { theFxHelper.mPreviewSeed = seed; }
        ~PreviewScope() { theFxHelper.mPreviewSeed = 0; }
    } preview(seed);
	if ( cgi_Argc() > 2 && !Q_stricmp( CG_Argv( 2 ), "muzzle" ) )
	{
		theFxScheduler.PlayEffect( file, cg.snap ? cg.snap->ps.clientNum : 0 );
		CG_Printf("fxplay: %s at weapon muzzle\n", file);
		return;
	}
	const float dist = cgi_Argc() > 2 ? atof( CG_Argv( 2 ) ) : 0.0f;
	vec3_t org, fwd;
	VectorMA( cg.refdef.vieworg, dist, cg.refdef.viewaxis[0], org );
	VectorCopy( cg.refdef.viewaxis[0], fwd );
	theFxScheduler.PlayEffect( file, org, fwd );
	CG_Printf("fxplay: %s at distance %.0f\n", file, dist);
}

typedef struct {
	const char	*cmd;
	void		(*func)(void);
} consoleCommand_t;

int cmdcmp( const void *a, const void *b ) {
	return Q_stricmp( (const char *)a, ((consoleCommand_t*)b)->cmd );
}

/* This array MUST be sorted correctly by alphabetical name field */
static consoleCommand_t	commands[] = {
	{ "cam_disable",		CMD_CGCam_Disable },	//gets out of camera mode for debuggin
	{ "cam_enable",			CGCam_Enable },	//gets into camera mode for precise camera placement
	{ "dpforcenext",		CG_DPNextForcePower_f },
	{ "dpforceprev",		CG_DPPrevForcePower_f },
	{ "dpinvnext",			CG_DPNextInventory_f },
	{ "dpinvprev",			CG_DPPrevInventory_f },
	{ "dpweapnext",			CG_DPNextWeapon_f },
	{ "dpweapprev",			CG_DPPrevWeapon_f },
	{ "forcenext",			CG_NextForcePower_f },
	{ "forceprev",			CG_PrevForcePower_f },
	{ "fxaudit", CG_FxAudit_f },
	{ "fxpulse", CG_FxPulse_f },
	{ "fxstep", CG_FxStep_f },
	{ "fxcurve", CG_FxCurve_f },
	{ "fxcam", CG_FxCamera_f },
	{ "fxplay",				CG_FxPlay_f },
	{ "fxsources", CG_FxSources_f },
	{ "invnext",			CG_NextInventory_f },
	{ "invprev",			CG_PrevInventory_f },
	{ "la_zoom",			CG_ToggleLAGoggles },
	{ "loadhud",			CG_LoadHud_f },
	{ "lock_disable",		Lock_Disable },	//player can move now
	{ "nextframe",			CG_TestModelNextFrame_f },
	{ "nextskin",			CG_TestModelNextSkin_f },
	{ "prevframe",			CG_TestModelPrevFrame_f },
	{ "prevskin",			CG_TestModelPrevSkin_f },
	{ "tcmd",				CG_TargetCommand_f },
	{ "testG2Model",		CG_TestG2Model_f},
	{ "testanglespost",		CG_TestModelSetAnglespost_f},
	{ "testanglespre",		CG_TestModelSetAnglespre_f},
	{ "testanimate",		CG_TestModelAnimate_f},
	{ "testlistbones",		CG_ListModelBones_f},
	{ "testlistsurfaces",	CG_ListModelSurfaces_f},
	{ "testmodel",			CG_TestModel_f },
	{ "testsurface",		CG_TestModelSurfaceOnOff_f },
	{ "viewpos",			CG_Viewpos_f },
	{ "weapnext",			CG_NextWeapon_f },
	{ "weapon",				CG_Weapon_f },
	{ "weapprev",			CG_PrevWeapon_f },
	{ "writecam",			CG_WriteCam_f },
	{ "zoom",				CG_ToggleBinoculars },
};

static const size_t numCommands = ARRAY_LEN( commands );

/*
=================
CG_ConsoleCommand

The string has been tokenized and can be retrieved with
Cmd_Argc() / Cmd_Argv()
=================
*/
qboolean CG_ConsoleCommand( void ) {
	consoleCommand_t	*command = NULL;

	command = (consoleCommand_t *)Q_LinearSearch( CG_Argv( 0 ), commands, numCommands, sizeof( commands[0] ), cmdcmp );

	if ( !command )
		return qfalse;

	command->func();
	return qtrue;
}

static const char *gcmds[] = {
	"bow",
	"entitylist",
	"difficulty",
	"flourish",
	"force_absorb",
	"force_distract",
	"force_grip",
	"force_heal",
	"force_protect",
	"force_pull",
	"force_rage",
	"force_sight",
	"force_speed",
	"force_throw",
	"give",
	"gloat",
	"god",
	"invuse",
	"kill",
	"meditate",
	"nav",
	"noclip",
	"notarget",
	"npc",
	"playermodel",
	"playerteam",
	"playertint",
	"runscript",
	"saber",
	"saberAttackCycle",
	"saberColor",
	"saberblade",
	"secrets",
	"setForceAll",
	"setSaberAll",
	"setobjective",
	"setviewpos",
	"taunt",
	"undying",
	"use_bacta",
	"use_electrobinoculars",
	"use_lightamp_goggles",
	"use_seeker",
	"use_sentry",
	"viewobjective"
};
static const size_t numgcmds = ARRAY_LEN( gcmds );

/*
=================
CG_InitConsoleCommands

Let the client system know about all of our commands
so it can perform tab completion
=================
*/
void CG_InitConsoleCommands( void ) {
	size_t i;

	for ( i = 0 ; i < numCommands ; i++ )
		cgi_AddCommand( commands[i].cmd );

	//
	// the game server will interpret these commands, which will be automatically
	// forwarded to the server after they are not recognized locally
	//
	for( i = 0; i < numgcmds; i++ )
		cgi_AddCommand( gcmds[i] );
}
