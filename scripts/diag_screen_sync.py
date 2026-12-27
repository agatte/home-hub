"""Show the screen-sync agent's capture monitor, RGB and scene luma."""
import mss

from backend.services.pc_agent.screen_sync_agent import capture_dominant_color

with mss.mss() as sct:
    print(f"Monitors detected: {len(sct.monitors) - 1}")
    for i, m in enumerate(sct.monitors):
        marker = " <- agent samples this" if i == 1 else ""
        print(f"  monitor[{i}]: {m}{marker}")

sample = capture_dominant_color()
print()
if sample is None:
    print("Agent capture returned None")
else:
    (r, g, b), luma = sample
    print(f"RGB=({r:3d},{g:3d},{b:3d})  hex=#{r:02x}{g:02x}{b:02x}  luma={luma}")
