// The default channel may contain baked light. Every additional named
// channel must be empty at full modulation, independently of the live curve.
template <typename Record>
static bool emptyStyleChannels(const Record &node)
{
	bool ended = false;
	for (unsigned slot = 0; slot < sizeof(node.styles); ++slot)
	{
		const unsigned style = node.styles[slot];
		if (style == LS_LSNONE)
		{
			ended = true;
			continue;
		}
		if (ended || style >= MAX_LIGHT_STYLES) return false;
		if (style == 0) continue;
		for (int c = 0; c < 3; ++c)
			if (node.ambientLight[slot][c] || node.directLight[slot][c]) return false;
	}
	return true;
}

static bool hasLitStyleReplacement(bool emptyStyles, float dc)
{
	// Below this scene-linear DC, even positive coefficients can leave the
	// receiver black at the framebuffer. Keep the original lighting source.
	return !emptyStyles || dc >= .001f;
}
