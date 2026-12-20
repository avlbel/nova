"""Foreign libraries use the ordinary three-column driver and the same early return."""

from versus_c.pipeline.manual import FORMULAS

RUST = """
#[no_mangle]
pub unsafe extern "C" fn batch(len:usize, a:*const usize, p:*mut usize) {
    let n = len/3;
    let src = std::slice::from_raw_parts(a,len);
    let dst = std::slice::from_raw_parts_mut(p,len);
    let (xs,rest) = src.split_at(n);
    let (ys,zs) = rest.split_at(n);
    let (rows,views) = dst.split_at_mut(n);
    let (left,right) = views.split_at_mut(n);
    for i in 0..n {
        let (x,y,z)=(xs[i],ys[i],zs[i]);
        PRODUCER
        rows[i]=v as usize;
        SEPARATE
        left[i]=(FIRST) as usize;
        right[i]=(SECOND) as usize;
    }
}
"""

GO = """
package main
import "C"
import "unsafe"

//export batch
func batch(length C.size_t, a, dst *C.size_t) {
    n := int(length)/3
    src := unsafe.Slice(a, int(length))
    out := unsafe.Slice(dst, int(length))
    rows, left, right := out[:n], out[n:2*n], out[2*n:]
    for i:=0; i<n; i++ {
        x,y,z := src[i],src[n+i],src[2*n+i]
        PRODUCER
        rows[i]=C.size_t(v)
        SEPARATE
        left[i]=C.size_t(FIRST)
        right[i]=C.size_t(SECOND)
    }
}
func main() {}
"""

GOOSE = """
export fn apply(src: const u64[:], dst: u64[:]) -> i64 {
    let n = src.len / 3;
    var i:i64 = 0;
    while i<n {
        let x=src[i];
        let y=src[n+i];
        let z=src[2*n+i];
        PRODUCER
        dst[i]=v;
        SEPARATE
        dst[n+i]=(FIRST);
        dst[2*n+i]=(SECOND);
        i+=1;
    }
    return src.len;
}
fn main() {}
"""

BODIES = {
    "rust": {
        "clock": """if x>=24 || y>=60 || z>=60 { right[0]=i; return; }
        let v=(x*3600+y*60+z) as u32;""",
        "blend": """let w=(z&15) as u32;
        let v=((x as u32 & 65535)*(16-w)+(y as u32 & 65535)*w)/16;""",
        "stock": "let v=((x&4095)+(y&4095)+(z&4095)) as u32;",
    },
    "go": {
        "clock": """if x>=24 || y>=60 || z>=60 { right[0]=C.size_t(i); return }
        v:=uint32(x*3600+y*60+z)""",
        "blend": """w:=uint32(z&15)
        v:=((uint32(x)&65535)*(16-w)+(uint32(y)&65535)*w)/16""",
        "stock": "v:=uint32((x&4095)+(y&4095)+(z&4095))",
    },
    "goose": {
        "clock": """if x>=24 || y>=60 || z>=60 { dst[2*n]=i as u64; return src.len; }
        let v=(x*3600+y*60+z) as u32;""",
        "blend": """let w=(z&15) as u32;
        let v=(((x&65535) as u32)*(16-w)+((y&65535) as u32)*w)/16;""",
        "stock": "let v=((x&4095)+(y&4095)+(z&4095)) as u32;",
    },
}

SEPARATE = {
    "rust": "}\n    for i in 0..n {\n        let v=rows[i] as u32;",
    "go": "}\n    for i:=0;i<n;i++ {\n        v:=uint32(rows[i])",
    "goose": "i+=1;\n    }\n    i=0;\n    while i<n {\n        let v=dst[i] as u32;",
}


def peer(task, mode):
    first, second = FORMULAS[task]
    template = {"goose": GOOSE, "go": GO, "rust": RUST}[mode]
    return (
        template.replace("FIRST", first)
        .replace("SECOND", second)
        .replace("PRODUCER", BODIES[mode][task])
        .replace("SEPARATE", SEPARATE[mode] if task == "clock" else "")
    )
