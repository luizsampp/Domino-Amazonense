from PIL import Image, ImageDraw

# Função para desenhar uma peça de dominó (lado esquerdo e direito)
def draw_domino(left, right, size=200):
    w, h = size * 2, size
    img = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)

    # Linha do meio
    d.line([(size, 0), (size, h)], fill=(0, 0, 0), width=4)

    # Bordas
    d.rectangle([0, 0, w - 1, h - 1], outline=(0, 0, 0), width=4)

    # Função auxiliar para desenhar pips (pontinhos)
    def draw_pips(x_offset, number):
        positions = {
            0: [],
            1: [(0.5, 0.5)],
            2: [(0.25, 0.25), (0.75, 0.75)],
            3: [(0.25, 0.25), (0.5, 0.5), (0.75, 0.75)],
            4: [(0.25, 0.25), (0.25, 0.75), (0.75, 0.25), (0.75, 0.75)],
            5: [(0.25, 0.25), (0.25, 0.75), (0.5, 0.5), (0.75, 0.25), (0.75, 0.75)],
            6: [(0.25, 0.25), (0.25, 0.5), (0.25, 0.75),
                (0.75, 0.25), (0.75, 0.5), (0.75, 0.75)],
        }
        r = 10  # raio dos pontinhos
        for px, py in positions[number]:
            cx = x_offset + px * size
            cy = py * size
            d.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(0, 0, 0))

    # Desenha os lados
    draw_pips(0, left)
    draw_pips(size, right)

    return img


# Gera todas as combinações 0–0 até 6–6
for i in range(7):
    for j in range(i, 7):
        img = draw_domino(i, j)
        filename = f"domino_{i}-{j}.png"
        img.save(filename)
        print(f"✅ Gerado {filename}")
