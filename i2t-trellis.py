"""img2three reference: TRELLIS.2-4B (microsoft, MIT) turns each subject's picture into a textured mesh; scored by the same scorer.
Run with TRELLIS.2's own venv and a free 24 GB GPU (wrap in ./lanes-window.sh when the lane is up):
    CUDA_VISIBLE_DEVICES=0 ~/GIT/TRELLIS.2/.venv/bin/python i2t-trellis.py [subject ...]
Uses ~/GIT/TRELLIS.2/local-4b (the HF checkpoints linked, pipeline.json with ZhengPeng7/BiRefNet, MIT, as the background
remover instead of the gated, non-commercial briaai/RMBG-2.0). Needs access to the gated facebook/dinov3-vitl16-pretrain-lvd1689m.
Seed 1. TRELLIS has no fixed facing, so each mesh is scored at yaw 0/90/180/270 and the best kept (recorded). Output:
~/i2t-runs/trellis/<subject>.glb, renders, scores.json."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("ATTN_BACKEND", "xformers")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
HERE = Path(__file__).resolve().parent
TRELLIS = Path.home() / "GIT" / "TRELLIS.2"
OUT = Path(os.environ.get("I2T_RUNS", Path.home() / "i2t-runs")) / "trellis"
sys.path.insert(0, str(TRELLIS))
token_file = HERE / "HF_TOKEN.txt"
if token_file.exists():
    os.environ.setdefault("HF_TOKEN", token_file.read_text().strip())


def local_pipeline_dir() -> Path:
    from huggingface_hub import snapshot_download
    snap = Path(snapshot_download("microsoft/TRELLIS.2-4B"))
    d = TRELLIS / "local-4b"
    d.mkdir(exist_ok=True)
    if not (d / "ckpts").exists():
        (d / "ckpts").symlink_to(snap / "ckpts")
    cfg = json.loads((snap / "pipeline.json").read_text())
    cfg["args"]["rembg_model"]["args"]["model_name"] = "ZhengPeng7/BiRefNet"
    (d / "pipeline.json").write_text(json.dumps(cfg, indent=1))
    return d


def picture(subject: str) -> Path:
    if subject == "spitfire":
        return Path.home() / "GIT" / "imagemodels" / "h291" / "spitfire.png"
    return HERE / "task_data" / f"i2t_{subject}" / "reference" / "reference.png"


def score(glb: Path, subject: str) -> dict:
    views = "front,side,top" if subject == "spitfire" else "front"
    ref = HERE / "task_data" / f"i2t_{subject}" / "reference" / "ref-views.json"
    best = None
    for yaw in (0, 90, 180, 270):
        out = OUT / f"{subject}-score-{yaw}.json"
        subprocess.run(["node", str(HERE / "task_data/_shared/ThreeScorer/score.mjs"), "--glb", str(glb), "--ref", str(ref),
                        "--views", views, "--rotate-y", str(yaw), "--out", str(out), "--png-dir", str(OUT / f"{subject}-renders-{yaw}")],
                       check=True, capture_output=True, timeout=300)
        r = json.loads(out.read_text())
        iou = sum(v["iou"] for v in r["views"].values()) / len(r["views"])
        col = sum(v["colour"] for v in r["views"].values()) / len(r["views"])
        if best is None or iou > best["silhouette"]:
            best = {"yaw": yaw, "silhouette": round(iou, 3), "colour": round(col, 3), "views": r["views"], "depth_ratio": r["depth_ratio"]}
    return best


def export(mesh, path: Path) -> None:
    """The textured mesh as GLB: decimated to ~200k triangles, 1024 px texture (TRELLIS.2's example uses 1M / 4096)."""
    import o_voxel
    mesh.simplify(16777216)
    o_voxel.postprocess.to_glb(vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs, coords=mesh.coords,
                               attr_layout=mesh.layout, voxel_size=mesh.voxel_size, aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
                               decimation_target=int(os.environ.get("I2T_TRIANGLES", 200000)),
                               texture_size=int(os.environ.get("I2T_TEXTURE", 1024)),
                               remesh=True, remesh_band=1, remesh_project=0).export(str(path))


def main() -> None:
    from PIL import Image
    from trellis2.pipelines import Trellis2ImageTo3DPipeline
    if sys.argv[1:2] == ["--image"]:   # any picture to one GLB, no scoring (image-to-mesh.sh)
        src, dst = Path(sys.argv[2]), Path(sys.argv[3])
        pipe = Trellis2ImageTo3DPipeline.from_pretrained(str(local_pipeline_dir()))
        pipe.cuda()
        pipe.rembg_model.model.float()
        t0 = time.time()
        export(pipe.run(Image.open(src), seed=int(os.environ.get("I2T_SEED", 1)))[0], dst)
        print(json.dumps({"out": str(dst), "seconds": round(time.time() - t0, 1)}))
        return
    subjects = sys.argv[1:] or ["well", "stall", "lamp_post", "spitfire"]
    OUT.mkdir(parents=True, exist_ok=True)
    pipe = Trellis2ImageTo3DPipeline.from_pretrained(str(local_pipeline_dir()))
    pipe.cuda()
    pipe.rembg_model.model.float()   # ZhengPeng7/BiRefNet ships fp16 weights; TRELLIS's wrapper feeds fp32 (Input/bias type error)
    results = {}
    for s in subjects:
        t0 = time.time()
        path = OUT / f"{s}.glb"
        export(pipe.run(Image.open(picture(s)), seed=1)[0], path)
        gen_s = round(time.time() - t0, 1)
        results[s] = {"seconds": gen_s, **score(path, s)}
        print(json.dumps({s: results[s]}), flush=True)
    (OUT / "scores.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
