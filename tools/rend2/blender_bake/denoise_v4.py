"""Denoise each UV island independently and regenerate safe page padding."""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from lightmap_charts import charts_from_bsp,raster_chart,fill_chart,dilate_padding,merge_uv_fragments
from oidn_lightmap import LightmapDenoiser


def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True,type=Path);a=p.parse_args()
    folder=a.input.resolve();report=json.loads((folder/'bake-report.json').read_text())
    tile=report['tile_size'];refine=json.loads((OUT/'v3/material-report.json').read_text())
    models=sorted({int(r['mesh'][1:]) for r in refine['excluded_movers'] if r['mesh'].startswith('*')})
    charts=charts_from_bsp((OUT/'v4/inputs/maps/kor1.bsp').read_bytes(),models)
    inventory=json.loads((OUT/'inventory.json').read_text())
    cutouts={n for n,s in inventory['shaders'].items() if 'alphafunc' in s['text'].lower()}
    denoise=LightmapDenoiser(OUT/'blender-4.2.3-windows-x64/blender.shared')
    metrics=[];started=time.time()
    for page in report['pages']:
        coverage=np.zeros((tile,tile),bool)
        bake_coverage=np.load(folder/('direct_raw_%04d.npy'%page),mmap_mode='r')[:,:,3]>.5
        page_charts=[]
        for chart in charts[page]:
            bounds,mask=raster_chart(chart,tile,16)
            mask&=bake_coverage[bounds]
            if not mask.any():continue
            page_charts.append((chart,bounds,mask));coverage[bounds]|=mask
        page_charts=merge_uv_fragments(page_charts,tile)
        np.save(folder/('coverage_%04d.npy'%page),coverage)
        for label in ('direct','indirect'):
            raw=np.load(folder/('%s_raw_%04d.npy'%(label,page)))
            result=raw.copy();result[:,:,:3]=0
            for chart,bounds,mask in page_charts:
                crop=raw[bounds][:,:,:3]
                if mask.sum()>=16 and not chart['shaders'].intersection(cutouts) and float(crop[mask].max())>1e-7:
                    filled=fill_chart(crop,mask)
                    # Give the network context from this island, even at page edges.
                    filled=np.pad(filled,((16,16),(16,16),(0,0)),mode='edge')
                    filtered=denoise(filled)[16:-16,16:-16]
                    result[bounds][:,:,:3][mask]=filtered[mask]
                else:result[bounds][:,:,:3][mask]=crop[mask]
            padded,padding_mask=dilate_padding(result[:,:,:3],coverage,max(4,tile//128))
            result[:,:,:3]=padded;result[:,:,3]=1
            np.save(folder/('%s_%04d.npy'%(label,page)),result)
            old=raw[:,:,:3][coverage];new=result[:,:,:3][coverage]
            metrics.append(dict(page=page,layer=label,charts=len(page_charts),valid_pixels=int(coverage.sum()),
                raw_luminance_mean=float((old@np.array([.2126,.7152,.0722])).mean()),
                filtered_luminance_mean=float((new@np.array([.2126,.7152,.0722])).mean()),
                rms_removed=float(np.sqrt(np.mean((old-new)**2)))))
            print('DENOISED',page,label,'charts',len(page_charts),'filter',denoise.kind,flush=True)
    output=dict(status='passed',filter=denoise.kind,island_isolation=True,cutout_charts_filtered=False,
        padding_texels=max(4,tile//128),seconds=time.time()-started,pages=metrics)
    (folder/'denoise-report.json').write_text(json.dumps(output,indent=2));denoise.close()


if __name__=='__main__':main()
