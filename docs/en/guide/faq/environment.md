# Environment Configuration

## DLL initialization routine failed

**Cause**: Missing Visual C++ Redistributable or onnx version incompatibility.

**Solution**: Check the failing DLL, the engine environment and Python architecture. Install the matching Visual C++ runtime if missing. Check the failing stage in the [diagnostic guide](./by-stage.md) before changing package versions.
