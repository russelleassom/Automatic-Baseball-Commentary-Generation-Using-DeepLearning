"""Model estimates of *perceived* race from photos. Estimates are leads to be checked, never labels.

Uses DeepFace's race model (free). Its categories are mapped onto the categories in MLB's diversity report; categories
MLB doesn't list stay unmapped. Known limitations: strongest on Black/White faces, weakest on Latino/Hispanic, tends to
default to 'White' when unsure, and it estimates how a face is perceived, not how a person identifies."""
import pandas as pd

from .. import config
from .images import INDEX, PHOTO_DIR

OUT = config.DATA / "players" / "estimates.csv"
CATEGORY_MAP = {"black": "Black", "white": "White", "latino hispanic": "Latino/Hispanic", "asian": "Asian",
                "indian": "Asian", "middle eastern": "Unmapped (Middle Eastern)"}


def to_mlb_category(dominant):
    return CATEGORY_MAP.get(dominant, "Unmapped")


def summarize(faces):
    """From DeepFace's list of detected faces pick the largest; report how many there were."""
    if not faces:
        return {"status": "no_face"}
    f = max(faces, key=lambda x: x["region"]["w"] * x["region"]["h"])
    probs = {k: v / 100 for k, v in f["race"].items()}
    dom = f["dominant_race"]
    return {"status": "ok" if len(faces) == 1 else "multiple_faces", "n_faces": len(faces),
            "face_px": f["region"]["w"], "dominant": dom, "model_estimate": to_mlb_category(dom),
            "confidence": round(probs[dom], 3), **{f"p_{k.replace(' ', '_')}": round(v, 3) for k, v in probs.items()}}


def run():
    from deepface import DeepFace
    idx = pd.read_csv(INDEX)
    rows = []
    for _, r in idx.iterrows():
        row = {"player_id": r["player_id"]}
        try:
            faces = DeepFace.analyze(img_path=str(PHOTO_DIR / r["file"]), actions=["race"],
                                     detector_backend="retinaface", enforce_detection=True, silent=True)
            row.update(summarize(faces))
        except ValueError:                    # DeepFace raises ValueError when no face is found
            row["status"] = "no_face"
        except Exception as e:                # unreadable image etc.; keep going
            row["status"] = f"error: {type(e).__name__}"
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT, index=False)
    return df
