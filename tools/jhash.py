"""Bob Jenkins lookup3 hashlittle (used by the game for localization keys)."""
def rot(x,k): return ((x<<k)|(x>>(32-k)))&0xffffffff
def hashlittle(data, initval=0):
    if isinstance(data,str): data=data.encode()
    n=len(data); a=b=c=(0xdeadbeef+n+initval)&0xffffffff; M=0xffffffff; p=0
    while n>12:
        a=(a+int.from_bytes(data[p:p+4],'little'))&M; b=(b+int.from_bytes(data[p+4:p+8],'little'))&M; c=(c+int.from_bytes(data[p+8:p+12],'little'))&M
        a=(a-c)&M; a^=rot(c,4); c=(c+b)&M
        b=(b-a)&M; b^=rot(a,6); a=(a+c)&M
        c=(c-b)&M; c^=rot(b,8); b=(b+a)&M
        a=(a-c)&M; a^=rot(c,16); c=(c+b)&M
        b=(b-a)&M; b^=rot(a,19); a=(a+c)&M
        c=(c-b)&M; c^=rot(b,4); b=(b+a)&M
        n-=12; p+=12
    if n==0: return c
    t=data[p:p+n]+b'\0'*(12-n)
    a=(a+int.from_bytes(t[0:4],'little'))&M; b=(b+int.from_bytes(t[4:8],'little'))&M; c=(c+int.from_bytes(t[8:12],'little'))&M
    c^=b; c=(c-rot(b,14))&M; a^=c; a=(a-rot(c,11))&M; b^=a; b=(b-rot(a,25))&M
    c^=b; c=(c-rot(b,16))&M; a^=c; a=(a-rot(c,4))&M; b^=a; b=(b-rot(a,14))&M
    c^=b; c=(c-rot(b,24))&M
    return c
