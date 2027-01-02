"""Train the corner model and find the corners of a flight. Needs PyTorch and a GPU.

    python -m lap3d.vision.train fit --out run --epochs 14      train on 13p, 14p, 15p, 17p, check on 18p
    python -m lap3d.vision.train find --out run --flights 18p   write run/corners-18p.npz

`fit` writes run/last.pt after each epoch and goes on from there when it starts again.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from lap3d.source import DATA
from lap3d.vision.corners import Corners, save
from lap3d.vision.decode import find_corners, group
from lap3d.vision.model import CELL, CENTRE_SCALE, CornerModel, loss_of
from lap3d.vision.pictures import LABELS, PICTURES, fetch_archive, find_pictures

TRAIN, CHECK = ("13p", "14p", "15p", "17p"), "18p"
BLUR = 1.2  # cells, the width of a corner in the heat map
SWAP = [1, 0, 3, 2]  # the corners of a mirrored gate


class Pictures(Dataset):
    """Pictures of some flights with their corners. `corners` is None when there are no labels."""

    def __init__(
        self, flights, data: Path, every: int = 1, labels: bool = True, mirror: bool = False, shrink: int = 1
    ):
        self.rows, self.mirror, self.shrink = [], mirror, shrink
        for flight in flights:
            files = find_pictures(fetch_archive(flight, PICTURES, data))
            folder = fetch_archive(flight, LABELS, data) if labels else None
            known = {p.stem: p for p in folder.rglob("[0-9]*_*.txt")} if folder else {}
            files = [f for f in files if not labels or f.stem in known]
            self.rows += [(f, known.get(f.stem)) for f in files[::every]]

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, k: int):
        path, label = self.rows[k]
        image = Image.open(path).convert("RGB")
        if self.shrink > 1:
            image = image.reduce(self.shrink)
        picture = np.asarray(image)
        h, w = picture.shape[:2]
        gates = _read_gates(label) if label else np.zeros((0, 14))
        if self.mirror and torch.rand(1).item() < 0.5:
            picture = picture[:, ::-1]
            gates = mirror(gates)
        heat, near, places = targets(gates, h, w)
        tensor = torch.from_numpy(picture.transpose(2, 0, 1).copy())
        return tensor, torch.from_numpy(heat), torch.from_numpy(near), torch.from_numpy(places)


def _read_gates(path: Path) -> np.ndarray:
    """Return [g, 14]: centre x, y of the box, then x, y, seen of the four corners. All from 0 to 1."""
    lines = [line.split() for line in path.read_text().splitlines() if line.strip()]
    table = np.array(lines, dtype=float).reshape(-1, 17)
    return np.column_stack([table[:, 1:3], table[:, 5:]])


def mirror(gates: np.ndarray) -> np.ndarray:
    """Return the gates of the picture that is mirrored left to right."""
    out = gates.copy()
    out[:, 0] = 1 - out[:, 0]
    corners = out[:, 2:].reshape(-1, 4, 3)[:, SWAP]
    corners[..., 0] = 1 - corners[..., 0]
    out[:, 2:] = corners.reshape(-1, 12)
    return out


def targets(gates: np.ndarray, h: int, w: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return heat [4, h/4, w/4], near [4, h/4, w/4] and places [16, h/4, w/4] for one picture."""
    rows, columns = h // CELL, w // CELL
    heat = np.zeros((4, rows, columns), np.float32)
    near = np.zeros((4, rows, columns), np.float32)
    places = np.zeros((4, 4, rows, columns), np.float32)
    ys, xs = np.mgrid[:rows, :columns]
    for gate in gates:
        centre = gate[:2] * [w, h]
        for kind, (x, y, seen) in enumerate(gate[2:].reshape(4, 3)):
            cx, cy = x * w / CELL, y * h / CELL  # cells
            column, row = int(cx), int(cy)
            if not seen or not (0 <= column < columns and 0 <= row < rows):
                continue
            bump = np.exp(-((xs + 0.5 - cx) ** 2 + (ys + 0.5 - cy) ** 2) / (2 * BLUR**2))
            heat[kind] = np.maximum(heat[kind], bump)
            heat[kind, row, column] = 1.0
            box = np.s_[max(row - 1, 0) : row + 2, max(column - 1, 0) : column + 2]
            near[kind][box] = 1.0
            places[kind, 0][box] = cx - xs[box] - 0.5
            places[kind, 1][box] = cy - ys[box] - 0.5
            places[kind, 2][box] = (centre[0] - x * w) / CENTRE_SCALE
            places[kind, 3][box] = (centre[1] - y * h) / CENTRE_SCALE
    return heat, near, places.reshape(16, rows, columns)


def change_light(x: torch.Tensor) -> torch.Tensor:
    """Change brightness, contrast, colour and noise of each picture, and blur some of them."""
    n = len(x)

    def draw(low: float, high: float, channels: int = 1) -> torch.Tensor:
        return torch.empty(n, channels, 1, 1, device=x.device).uniform_(low, high)

    x = x.clamp(1e-3, 1) ** draw(0.6, 1.6)
    x = (x - 0.5) * draw(0.7, 1.3) + 0.5 + draw(-0.15, 0.15)
    x = x * draw(0.9, 1.1, 3) + torch.randn_like(x) * draw(0, 0.04)
    length = 2 * int(torch.randint(0, 4, (1,))) + 1
    if length > 1:  # the picture smears in a turn
        flat = bool(torch.rand(1) < 0.5)
        kernel = torch.ones(3, 1, *((1, length) if flat else (length, 1)), device=x.device) / length
        blurred = torch.nn.functional.conv2d(x, kernel, padding="same", groups=3)
        x = torch.where(draw(0, 1) < 0.3, blurred, x)
    return x.clamp(0, 1)


def fit(args) -> None:
    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    data = Pictures(args.train, args.data, every=args.every, mirror=True, shrink=args.shrink)
    check = Pictures([args.check], args.data, every=args.every * 5, shrink=args.shrink)
    loader = DataLoader(
        data, args.batch, shuffle=True, num_workers=args.workers, drop_last=True, pin_memory=device == "cuda",
        persistent_workers=args.workers > 0,
    )  # fmt: skip
    model = CornerModel(pretrained=not args.scratch).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.rate, weight_decay=1e-4)
    plan = torch.optim.lr_scheduler.OneCycleLR(
        optimizer, args.rate, total_steps=args.epochs * len(loader), pct_start=0.1
    )
    scaler = torch.amp.GradScaler(device, enabled=device == "cuda")
    first, history, last = 0, [], args.out / "last.pt"
    if last.exists():
        state = torch.load(last, map_location=device, weights_only=True)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        plan.load_state_dict(state["plan"])
        scaler.load_state_dict(state["scaler"])
        first, history = state["epoch"] + 1, state["history"]
        print(f"go on after epoch {state['epoch']}", flush=True)
    print(f"{len(data)} pictures to train, {len(check)} to check, on {device}", flush=True)
    for epoch in range(first, args.epochs):
        start, total = time.time(), 0.0
        model.train()
        for step, batch in enumerate(loader):
            x, heat, near, places = (t.to(device, non_blocking=True) for t in batch)
            with torch.autocast(device, enabled=device == "cuda"):
                maps = model(change_light(x.float() / 255))
            loss = loss_of(maps, heat, near, places)
            optimizer.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(optimizer)
            scaler.update()
            plan.step()
            total += float(loss.detach())
            if step % 100 == 0:
                print(f"  {epoch} {step}/{len(loader)} loss {total / (step + 1):.3f}", flush=True)
        result = {"epoch": epoch, "loss": total / len(loader), **measure(model, check, device, args)}
        history.append(result)
        print(json.dumps(result), f"{time.time() - start:.0f} s", flush=True)
        unfinished = last.with_suffix(".part")
        torch.save(
            {"model": model.state_dict(), "optimizer": optimizer.state_dict(), "plan": plan.state_dict(),
             "scaler": scaler.state_dict(), "epoch": epoch, "history": history},
            unfinished,
        )  # fmt: skip
        unfinished.rename(last)
        (args.out / "history.json").write_text(json.dumps(history, indent=1))
    torch.save(model.state_dict(), args.out / "corners.pt")


@torch.no_grad()
def maps_of(model, pictures: Pictures, device: str, args):
    """Yield the index and the maps of each picture, the heat after the sigmoid."""
    model.eval()
    loader = DataLoader(pictures, args.batch, num_workers=args.workers)
    k = 0
    for x, *_ in loader:
        with torch.autocast(device, enabled=device == "cuda"):
            maps = model(x.to(device).float() / 255).float()
        maps[:, :4] = torch.sigmoid(maps[:, :4])
        for one in maps.cpu().numpy():
            yield k, one
            k += 1


def measure(model, pictures: Pictures, device: str, args, reach: float = 12.0) -> dict[str, float]:
    """Compare the corners with the labels. A corner is found when it is closer than `reach` px."""
    errors, labels, found_count = [], 0, 0
    for k, maps in maps_of(model, pictures, device, args):
        found = find_corners(maps)
        found_count += len(found)
        gates = _read_gates(pictures.rows[k][1])
        for kind in range(4):
            have = found[found[:, 0] == kind, 1:3]
            want = gates[:, 2 + 3 * kind : 5 + 3 * kind]
            want = want[want[:, 2] > 0, :2] * [maps.shape[2] * CELL, maps.shape[1] * CELL]
            labels += len(want)
            if len(have) and len(want):
                distance = np.linalg.norm(want[:, None] - have[None], axis=2).min(axis=1)
                errors += distance[distance < reach].tolist()
    return {
        "found": len(errors) / max(labels, 1),
        "right": len(errors) / max(found_count, 1),
        "px": float(np.median(errors)) if errors else float("nan"),
        "px90": float(np.percentile(errors, 90)) if errors else float("nan"),
    }


def find(args) -> None:
    """Write the corners of all pictures of some flights."""
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CornerModel().to(device)
    model.load_state_dict(torch.load(args.out / "corners.pt", map_location=device, weights_only=True))
    for flight in args.flights:
        pictures = Pictures([flight], args.data, every=args.every, labels=False, shrink=args.shrink)
        times = [int(path.stem.split("_")[1]) * 1e-6 for path, _ in pictures.rows]
        index, pixels, seen, score = [], [], [], []
        for k, maps in maps_of(model, pictures, device, args):
            p, s, c = group(find_corners(maps))
            index += [k] * len(p)
            pixels.append(p * args.shrink)
            seen.append(s)
            score.append(c)
        corners = Corners(
            np.array(times),
            np.array(index, int),
            np.concatenate(pixels),
            np.concatenate(seen),
            np.concatenate(score),
        )
        save(args.out / f"corners-{flight}.npz", corners)
        print(f"{flight}: {len(times)} pictures, {int(corners.seen.sum())} corners", flush=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("job", choices=["fit", "find"])
    parser.add_argument("--out", type=Path, default=Path("run"))
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--train", nargs="+", default=list(TRAIN))
    parser.add_argument("--check", default=CHECK)
    parser.add_argument("--flights", nargs="+", default=[CHECK])
    parser.add_argument("--epochs", type=int, default=14)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--rate", type=float, default=1e-3)
    parser.add_argument("--every", type=int, default=1, help="use only each n-th picture")
    parser.add_argument(
        "--shrink",
        type=int,
        default=1,
        choices=(1, 2, 4),
        help="make the pictures smaller, for a run without a GPU",
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--scratch", action="store_true", help="start without the ImageNet weights")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    {"fit": fit, "find": find}[args.job](args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
