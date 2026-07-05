// mmap_demo.flux — memory-map a file and read slices without File.read copying.

var path = "/tmp/flux_mmap_demo.txt"
File.write(path, "adapter=demo rank=4 alpha=8\npayload\n")

var mapped = MMap.open(path)
print("path:", mapped["path"])
print("size:", MMap.len(mapped))
print("prefix:", MMap.slice(mapped, 0, 24))
print("first byte:", MMap.byte(mapped, 0))
print("closed:", MMap.close(mapped))

File.delete(path)
