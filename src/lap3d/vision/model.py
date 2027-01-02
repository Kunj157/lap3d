"""The corner model: a picture goes in, maps with the gate corners come out.

The maps have one cell for 4 x 4 pixels. Channels: 4 heat maps, one for each corner of a gate (top left, top
right, bottom right, bottom left), 2 for the place of the corner next to the cell, and 2 for each corner that
point to the centre of its gate. With the last ones, the corners of one gate find each other.

The body is ResNet-18 from torchvision (BSD licence), which starts with weights from ImageNet.
"""

import torch
from torch import nn
from torch.nn import functional
from torchvision.models import ResNet18_Weights, resnet18

CELL = 4  # px
FINE = slice(4, 6)  # cells
CENTRE = slice(6, 14)  # in units of CENTRE_SCALE
CENTRE_SCALE = 64.0  # px
CHANNELS = 14
MEAN, SPREAD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)  # of the pictures that the body knows


class CornerModel(nn.Module):
    def __init__(self, pretrained: bool = False, width: int = 96):
        super().__init__()
        body = resnet18(weights=ResNet18_Weights.DEFAULT if pretrained else None)
        self.stem = nn.Sequential(body.conv1, body.bn1, body.relu, body.maxpool)
        self.stages = nn.ModuleList([body.layer1, body.layer2, body.layer3, body.layer4])
        self.side = nn.ModuleList([nn.Conv2d(n, width, 1) for n in (64, 128, 256, 512)])
        self.mix = nn.ModuleList([_block(width, width) for _ in range(3)])
        self.head = nn.Sequential(_block(width, width), nn.Conv2d(width, CHANNELS, 1))
        nn.init.constant_(self.head[-1].bias[:4], -4.6)  # at the start, almost no cell is a corner
        self.register_buffer("mean", torch.tensor(MEAN).view(1, 3, 1, 1), persistent=False)
        self.register_buffer("spread", torch.tensor(SPREAD).view(1, 3, 1, 1), persistent=False)

    def forward(self, pictures: torch.Tensor) -> torch.Tensor:
        """`pictures` are [n, 3, h, w] from 0 to 1. Returns [n, 14, h/4, w/4]. The heat is before the sigmoid."""
        x = self.stem((pictures - self.mean) / self.spread)
        levels = []
        for stage, side in zip(self.stages, self.side, strict=True):
            x = stage(x)
            levels.append(side(x))
        y = levels.pop()
        for mix in self.mix:
            below = levels.pop()
            y = mix(
                functional.interpolate(y, size=below.shape[-2:], mode="bilinear", align_corners=False) + below
            )
        return self.head(y)


def _block(a: int, b: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(inplace=True))


def loss_of(maps: torch.Tensor, heat: torch.Tensor, near: torch.Tensor, places: torch.Tensor) -> torch.Tensor:
    """Compare the maps with the targets of `train.targets`.

    `heat` [n, 4, h, w] is 1 at a corner and falls around it. `near` [n, 4, h, w] marks the cells around a
    corner, and `places` [n, 16, h, w] has for each corner the place next to the cell and the gate centre.
    """
    maps = maps.float()
    p = torch.sigmoid(maps[:, :4]).clamp(1e-5, 1 - 1e-5)
    is_corner = heat > 0.999
    hit = -((1 - p) ** 2) * torch.log(p) * is_corner
    miss = -((1 - heat) ** 4) * p**2 * torch.log(1 - p) * ~is_corner
    count = is_corner.sum().clamp(min=1)
    fine = maps[:, FINE].unsqueeze(1).expand(-1, 4, -1, -1, -1)
    centre = maps[:, CENTRE].unflatten(1, (4, 2))
    wanted = places.unflatten(1, (4, 4))
    off = functional.smooth_l1_loss(torch.cat([fine, centre], 2), wanted, reduction="none", beta=0.1)
    off = (off.sum(2) * near).sum() / near.sum().clamp(min=1)
    return (hit + miss).sum() / count + off
