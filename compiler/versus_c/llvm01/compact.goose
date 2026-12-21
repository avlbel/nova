struct Item { id: i32, stock: i32 }

export fn apply(items: Item[:]) -> i64 {
    var read: i64 = 0;
    var write: i64 = 0;
    while read < items.len {
        let item = items[read];
        if item.stock > 0 {
            items[write] = item;
            write += 1;
        }
        read += 1;
    }
    return write;
}
fn main() {}
