import ctypes as c
gpu = c.CDLL("libcuda.so.1")
def check(code, call):
    if code != 0:
        raise RuntimeError(f"{call} failed: CUDA error {code}")
check(gpu.cuInit(0), "cuInit")
device = c.c_int()
check(gpu.cuDeviceGet(c.byref(device), 0), "cuDeviceGet")
ctx = c.c_void_p()
check(gpu.cuCtxCreate_v2(c.byref(ctx), 0, device), "cuCtxCreate_v2")
try:
    free, total = c.c_size_t(), c.c_size_t()
    check(gpu.cuMemGetInfo_v2(c.byref(free), c.byref(total)), "cuMemGetInfo_v2")
    print(f"CUDA visible total: {total.value // 1024**2} MiB", flush=True)
    assert total.value == 2048 * 1024**2, total.value
    ptr = c.c_uint64()
    check(gpu.cuMemAlloc_v2(c.byref(ptr), c.c_size_t(64 * 1024**2)), "allocate 64 MiB")
    check(gpu.cuMemFree_v2(ptr), "free 64 MiB")
    print("64 MiB CUDA allocation/free: PASS", flush=True)
    result = gpu.cuMemAlloc_v2(c.byref(ptr), c.c_size_t(3 * 1024**3))
    if result == 0:
        gpu.cuMemFree_v2(ptr)
    assert result == 2, f"Expected CUDA OOM (2), got {result}"
    print("3 GiB allocation rejected at 2 GiB limit: PASS", flush=True)
finally:
    gpu.cuCtxDestroy_v2(ctx)
