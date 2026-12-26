#![forbid(unsafe_code)]
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

type Diff = Option<(usize, usize, usize, usize, usize)>;

fn compare(a: &[u8], b: &[u8], w: usize, h: usize, stride: usize) -> Result<Diff, &'static str> {
    let row = w.checked_mul(4).ok_or("overflow")?;
    let length = stride.checked_mul(h).ok_or("overflow")?;
    if !(1..=8192).contains(&w) || !(1..=8192).contains(&h)
        || w*h > 4096*2160 || stride < row || stride > row+16384
        || a.len()!=length || b.len()!=length {
        return Err("invalid RGBA8888 image");
    }
    let (mut left,mut top,mut right,mut bottom,mut count)=(w,h,0,0,0);
    for (y,(r,s)) in a.chunks_exact(stride).zip(b.chunks_exact(stride)).enumerate() {
        if r[..row]==s[..row] {continue;}
        for (x,(p,q)) in r[..row].chunks_exact(4).zip(s[..row].chunks_exact(4)).enumerate() {
            if p!=q {
                count+=1;
                left=left.min(x);
                right=right.max(x+1);
                top=top.min(y);
                bottom=y+1;
            }
        }
    }
    Ok((count>0).then_some((left,top,right,bottom,count)))
}

#[pyfunction]
fn rgba_diff(a: &[u8], b: &[u8], width: usize, height: usize, stride: usize) -> PyResult<Diff> {
    compare(a,b,width,height,stride).map_err(PyValueError::new_err)
}

#[pymodule]
fn luna_native(m: &Bound<'_,PyModule>) -> PyResult<()> {
    m.add("API",1)?;
    m.add_function(wrap_pyfunction!(rgba_diff,m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn edges() {
        let a=[0;24];
        let mut b=a;
        b[8]=1;
        assert_eq!(compare(&a,&b,2,2,12),Ok(None));
        b[3]=1;
        b[19]=1;
        assert_eq!(compare(&a,&b,2,2,12),Ok(Some((0,0,2,2,2))));
        assert!(compare(&a,&b,usize::MAX,2,12).is_err());
        assert!(compare(&a,&b,2,2,4).is_err());
        assert!(compare(&a,&b[..20],2,2,12).is_err());
    }
}
