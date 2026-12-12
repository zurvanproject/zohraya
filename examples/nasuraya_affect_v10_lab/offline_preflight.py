import os, ctypes as C, errno, socket, sys
lib=C.CDLL('libseccomp.so.2')
lib.seccomp_init.argtypes=[C.c_uint32]
lib.seccomp_init.restype=C.c_void_p
lib.seccomp_syscall_resolve_name.argtypes=[C.c_char_p]
lib.seccomp_rule_add.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
lib.seccomp_load.argtypes=[C.c_void_p]
ctx=lib.seccomp_init(0x7fff0000)
assert ctx
for n in [b'socket',b'connect',b'socketcall',b'io_uring_setup']:
 sn=lib.seccomp_syscall_resolve_name(n)
 if sn>=0: assert lib.seccomp_rule_add(ctx,0x00050000 | errno.EPERM,sn,0)==0
assert lib.seccomp_load(ctx)==0
for fam in [socket.AF_INET,socket.AF_INET6,socket.AF_UNIX]:
 try: socket.socket(fam)
 except OSError as e: assert e.errno==errno.EPERM
 else: raise RuntimeError('Network isolation failed')
print('socket preflight: IPv4, IPv6 and Unix sockets blocked',flush=True,file=__import__('sys').stderr)
