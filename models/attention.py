# models/attention.py
import torch
import torch.nn as nn
import torch.nn.functional as F

class ECA(nn.Module):
    """Efficient Channel Attention"""
    def __init__(self, channels, k_size=3):
        super().__init__()
        self.avg = nn.AdaptiveAvgPool2d(1)
        self.conv = nn.Conv1d(1, 1, kernel_size=k_size, padding=(k_size-1)//2, bias=False)
        self.sig = nn.Sigmoid()

    def forward(self, x):
        y = self.avg(x)                      # [B,C,1,1]
        y = self.conv(y.squeeze(-1).transpose(-1,-2)).transpose(-1,-2).unsqueeze(-1)
        y = self.sig(y)
        return x * y.expand_as(x)

class ChannelGate(nn.Module):
    def __init__(self, channels, reduction=16):
        super().__init__()
        hidden = max(channels // reduction, 4)
        self.mlp = nn.Sequential(
            nn.Conv2d(channels, hidden, 1, bias=False),
            nn.ReLU(inplace=True),
            nn.Conv2d(hidden, channels, 1, bias=False)
        )

    def forward(self, x):
        avg = F.adaptive_avg_pool2d(x, 1)
        maxp = F.adaptive_max_pool2d(x, 1)
        y = self.mlp(avg) + self.mlp(maxp)
        return torch.sigmoid(y)

class SpatialGate(nn.Module):
    def __init__(self,):
        super().__init__()
        self.conv = nn.Conv2d(2, 1, kernel_size=7, padding=7//2, bias=False)

    def forward(self, x):
        avg = torch.mean(x, dim=1, keepdim=True)
        maxp, _ = torch.max(x, dim=1, keepdim=True)
        y = torch.cat([avg, maxp], dim=1)
        y = self.conv(y)
        return torch.sigmoid(y)

class CBAM(nn.Module):
    """Convolutional Block Attention Module"""
    def __init__(self, channels, reduction=16):
        super().__init__()
        self.cg = ChannelGate(channels, reduction)
        self.sg = SpatialGate()

    def forward(self, x):
        x = x * self.cg(x)
        x = x * self.sg(x)
        return x