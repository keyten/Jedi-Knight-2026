#ifndef OPENJK_MAP_CONFIG_H
#define OPENJK_MAP_CONFIG_H

constexpr char MAP_CONFIG_DIRECTORY[] = "mapcfg/";

inline void Cmd_ExecMapConfig( const char *mapName ) {
	char filename[MAX_QPATH];
	const size_t length = strlen( mapName );
	if ( !length || length + sizeof( MAP_CONFIG_DIRECTORY ) + sizeof( ".cfg" ) - 1 > sizeof( filename ) ||
		mapName[0] == '/' || strstr( mapName, ".." ) ||
		strspn( mapName, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-/." ) != length ) {
		return;
	}

	Com_sprintf( filename, sizeof( filename ), "%s%s.cfg", MAP_CONFIG_DIRECTORY, mapName );
	void *script = nullptr;
	if ( FS_ReadFile( filename, &script ) < 0 ) {
		return;
	}

	Com_Printf( "execing %s\n", filename );
	Cbuf_ExecuteText( EXEC_INSERT, static_cast<const char *>( script ) );
	FS_FreeFile( script );
}

#endif
