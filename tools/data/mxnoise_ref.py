import math
M=0xffffffff
def rot(x,k): return ((x<<k)|(x>>(32-k)))&M
def bjfinal(a,b,c):
    c^=b; c=(c-rot(b,14))&M
    a^=c; a=(a-rot(c,11))&M
    b^=a; b=(b-rot(a,25))&M
    c^=b; c=(c-rot(b,16))&M
    a^=c; a=(a-rot(c,4))&M
    b^=a; b=(b-rot(a,14))&M
    c^=b; c=(c-rot(b,24))&M
    return c
def h2(x,y):
    s=(0xdeadbeef+(2<<2)+13)&M
    return bjfinal((s+x)&M,(s+y)&M,s)
def h3(x,y,z):
    s=(0xdeadbeef+(3<<2)+13)&M
    return bjfinal((s+x)&M,(s+y)&M,(s+z)&M)
def fade(t): return t*t*t*(t*(t*6-15)+10)
def g2(h,x,y):
    h&=7; u=x if h<4 else y; v=y if h<4 else x
    return (-u if h&1 else u)+(-2*v if h&2 else 2*v)
def g3(h,x,y,z):
    h&=15; u=x if h<8 else y
    v=y if h<4 else (x if h in(12,14) else z)
    return (-u if h&1 else u)+(-v if h&2 else v)
def lerp(a,b,t): return a+(b-a)*t
def ff(x):
    X=math.floor(x); return int(X)&M, x-X
def perlin2(x,y):
    X,fx=ff(x);Y,fy=ff(y);u=fade(fx);v=fade(fy)
    r=lerp(lerp(g2(h2(X,Y),fx,fy),g2(h2(X+1,Y),fx-1,fy),u),lerp(g2(h2(X,Y+1),fx,fy-1),g2(h2(X+1,Y+1),fx-1,fy-1),u),v)
    return 0.6616*r
def perlin3(x,y,z):
    X,fx=ff(x);Y,fy=ff(y);Z,fz=ff(z);u=fade(fx);v=fade(fy);w=fade(fz)
    def c(i,j,k): return g3(h3(X+i,Y+j,Z+k),fx-i,fy-j,fz-k)
    a=lerp(lerp(c(0,0,0),c(1,0,0),u),lerp(c(0,1,0),c(1,1,0),u),v)
    b=lerp(lerp(c(0,0,1),c(1,0,1),u),lerp(c(0,1,1),c(1,1,1),u),v)
    return 0.9820*lerp(a,b,w)
