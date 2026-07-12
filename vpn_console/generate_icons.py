"""生成 VPN 控制台的 PWA 图标"""
import struct, zlib, os

def create_png(size, output_path):
    """创建一个简单的火焰图标 PNG"""
    def chunk(chunk_type, data):
        c = chunk_type + data
        return struct.pack('>I', len(data)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)

    header = b'\x89PNG\r\n\x1a\n'
    ihdr = chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0))

    # 生成像素数据
    raw_data = b''
    cx = cy = size // 2
    for y in range(size):
        raw_data += b'\x00'  # filter none
        for x in range(size):
            dx = abs(x - cx) / cx
            dy = abs(y - cy) / cy
            dist = (dx*dx + dy*dy) ** 0.5

            # 火焰形状: 在圆形内 + 顶部变形
            in_circle = dist < 0.85

            # 火焰渐变色
            if in_circle:
                # 从中心向外: 白→黄→橙→红→透明
                t = dist / 0.85
                if t < 0.2:
                    r, g, b, a = 255, 255, 240, 255  # 白
                elif t < 0.4:
                    r, g, b, a = 255, 200, 50, 255   # 金黄
                elif t < 0.65:
                    r, g, b, a = 255, 120, 20, 230   # 橙
                elif t < 0.85:
                    r, g, b, a = 220, 50, 5, int(200 * (1 - (t-0.65)/0.2))  # 红渐变
                else:
                    r, g, b, a = 0, 0, 0, 0
            else:
                r, g, b, a = 0, 0, 0, 0

            raw_data += struct.pack('BBBB', r, g, b, a)

    idat = chunk(b'IDAT', zlib.compress(raw_data))
    iend = chunk(b'IEND', b'')

    with open(output_path, 'wb') as f:
        f.write(header + ihdr + idat + iend)

# 生成图标
static_dir = os.path.dirname(os.path.abspath(__file__))
create_png(192, os.path.join(static_dir, 'icon-192.png'))
create_png(512, os.path.join(static_dir, 'icon-512.png'))
print("图标已生成: icon-192.png, icon-512.png")
