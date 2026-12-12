# Generated Playback Fixtures

These two-second, silent color-test recordings contain no camera footage.
They exercise real browser decoding, MP4 seeking and the bundled HLS player.

Generated with FFmpeg:

```sh
ffmpeg -f lavfi -i testsrc2=size=160x90:rate=10 -t 2 -an -c:v libx264 \
  -pix_fmt yuv420p -g 10 -f hls -hls_time 1 -hls_list_size 0 \
  -hls_segment_filename part%d.ts clip.m3u8
ffmpeg -i clip.m3u8 -c copy -movflags +faststart clip.mp4
```
