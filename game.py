"""Здесь пишем основной игровой цикл"""

import pygame

from models import (
    Desk, Horse,
)
from settings import (
    WINDOW_HEIGHT, WINDOW_WIDTH, COLOR_ONE,
    COLOR_TWO, SIZE_SELL
)

def game():
    desk = Desk(
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        size_sell=SIZE_SELL,
        color_1=COLOR_ONE,
        color_2=COLOR_TWO,
    )

    white = {
        'horse1': Horse(0+SIZE_SELL, 0),
    }

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Chess")
    clock = pygame.time.Clock()

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        
        desk.draw(screen)
        white.get("horse1").draw(surface=screen)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    

if __name__ == "__main__":
    game()