"""Verify the Windows CUDA build and run a small computation on the RTX 3050."""

import torch


def verify_gpu() -> torch.device:
    available = torch.cuda.is_available()

    print(
        f"torch={torch.__version__} "
        f"runtime={torch.version.cuda} "
        f"available={available}"
    )

    if not available or torch.version.cuda != "12.8":
        raise SystemExit(
            "Check the active interpreter, cu128 wheels and NVIDIA driver."
        )

    device = torch.device("cuda:0")
    name = torch.cuda.get_device_name(device)

    print(f"GPU={name}")

    if "RTX 3050" not in name:
        raise SystemExit(
            "Unexpected GPU at cuda:0. Check device ordering."
        )

    x = torch.ones((32, 32), device=device)
    result = x @ x

    print(
        f"allocated={result.device} "
        f"bytes={torch.cuda.memory_allocated(device)}"
    )

    if result.device != device or not (result == 32).all().item():
        raise SystemExit("CUDA matrix multiplication failed.")

    return device


if __name__ == "__main__":
    verify_gpu()