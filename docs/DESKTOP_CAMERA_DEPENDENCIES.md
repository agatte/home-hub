# Windows camera dependencies

Use Python 3.13 x64. MediaPipe 0.10.33 pulls opencv-contrib-python.
Version 4.13.0.92 supplies both Haar XML files used for small face proposals.
Installing headless alongside it can overwrite cv2 even when pip check
succeeds. Never uninstall one provider in place.

Keep lean CI separate with headless alone. Full Windows and Linux profiles
need contrib because MediaPipe requires that distribution on both platforms.

## Integration hold for Linux

Hold integration until a safe migration is reviewed. The current
`scripts/deploy.sh` installs into the existing environment and will leave
the old headless package behind. Require a fresh side-by-side environment
for migration and rollback. A reverse pip install is unsafe for the same
reason. Preserve the original interpreter and its packages intact.

The manylinux 2.28 x86-64 wheel contains both Haar cascades and bundles
Qt5. Validate on a matching isolated Linux image without a display before
rollout. Check native dependencies including GL and X11, import cv2 and
MediaPipe, confirm a single provider and run camera and presence tests
with synthetic inputs. Include the Latitude camera shadow requirements.
Block rollout on missing libraries or if the host must stay Qt-free.
Any service change, hardware test or host package install needs separate
approval. Verify a switch back to the original environment in staging.

## Side-by-side rehearsal

From a development checkout use an unused candidate path. Keep the original
environment intact. Invoke each interpreter explicitly. Stop on any failure.

~~~powershell
python -m venv .venv-camera-candidate
$py = ".\.venv-camera-candidate\Scripts\python.exe"
& $py -m pip install -r requirements.txt -r requirements-desktop.txt
& $py -m pip check
& $py -B -m pytest --noconftest -p no:cacheprovider -q scripts/check_desktop_camera.py tests/test_camera_dependencies.py tests/test_emotion_capture_lux.py tests/test_emotion_capture_posture.py tests/test_emotion_capture_recovery.py
~~~

The explicit camera check uses simulated capture, synthetic frames and real
Haar classifiers. Rehearse rollback by returning to the original interpreter
and checking its path and OpenCV version with
`python -c "import sys, cv2; print(sys.executable, cv2.__version__)"`.
No launcher changes are needed for rehearsal.

## Live gate

Switch only during separately approved maintenance. Record original launcher
settings privately. Verify both supervisor and fallback support the candidate
path. Stop for launcher review if either requires a fixed path. Never move a
virtual environment. Stop the original worker through the approved procedure
before starting its replacement. Verify single ownership, six agents, real
capture, presence transitions and restoration of automatic exposure without
saving frames. On failure stop the replacement, restore the original launcher
selection and verify the original six agents again.
