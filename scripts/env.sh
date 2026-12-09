# Source this in every shell that uses the ground-station toolchain:
#   source ~/groundstation/scripts/env.sh
export GS_ROOT="$HOME/groundstation"
export GS_PREFIX="$GS_ROOT/prefix"
export PATH="$GS_PREFIX/bin:$PATH"
export LD_LIBRARY_PATH="$GS_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PKG_CONFIG_PATH="$GS_PREFIX/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
_pyver="$(python3 -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')"
export PYTHONPATH="$GS_PREFIX/lib/$_pyver/site-packages${PYTHONPATH:+:$PYTHONPATH}"
unset _pyver
# FPGA/firmware images are not needed for the simulator, but UHD looks here.
export UHD_IMAGES_DIR="$GS_PREFIX/share/uhd/images"
