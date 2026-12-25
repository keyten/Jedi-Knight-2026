/*
===========================================================================
Copyright (C) 2016, OpenJK contributors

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
#include "tr_local.h"

void R_PushDebugGroup(annotationLayer_t layer, const char* name)
{
	// The open groups, outermost first. A layer may be skipped (a stage outside
	// any view, e.g. a table built between frames): only what was pushed is popped.
	static annotationLayer_t open[8];
	static int numOpen = 0;
	while (numOpen > 0 && open[numOpen - 1] >= layer)
	{
		qglPopDebugGroupKHR();
		numOpen--;
	}
	if (layer == AL_NONE)
		return;
	assert(numOpen < (int)ARRAY_LEN(open));
	open[numOpen++] = layer;
	qglPushDebugGroupKHR(GL_DEBUG_SOURCE_APPLICATION, (GLuint)layer, -1, name);
}
