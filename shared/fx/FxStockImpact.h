/*
 * Visual surface selection shared by the SP and MP client game modules.
 * Include after the client headers, which provide material IDs.
 */
#ifndef FX_STOCK_IMPACT_H
#define FX_STOCK_IMPACT_H

static const char *FX_StockImpactEffect( int material )
{
	switch ( material )
	{
	case MATERIAL_SOLIDMETAL:
	case MATERIAL_HOLLOWMETAL:
		return "rend2/stock_contact_metal";
	case MATERIAL_CONCRETE:
	case MATERIAL_ROCK:
	case MATERIAL_DIRT:
	case MATERIAL_SAND:
	case MATERIAL_GRAVEL:
	case MATERIAL_SNOW:
		return "rend2/stock_contact_stone";
	case MATERIAL_GLASS:
	case MATERIAL_BPGLASS:
	case MATERIAL_SHATTERGLASS:
		return "rend2/stock_contact_glass";
	default:
		return NULL;
	}
}

#endif
