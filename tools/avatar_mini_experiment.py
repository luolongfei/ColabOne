"""CLI for pinned Avatar-Mini experimental source corrections."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import avatar_mini_patch
if __name__ == "__main__":
    avatar_mini_patch.main()
else:
    sys.modules[__name__] = avatar_mini_patch
