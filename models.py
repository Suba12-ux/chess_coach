"""Здесь описываем классы объектов"""

import os

import pygame
from settings import SIZE_SELL

class GemeParrent:

    def draw(self, width, height, surface, color, x=0, y=0):
        """Метод для отрисовки одного квадрата"""
        rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(surface, color, rect)


class Desk(GemeParrent):
    def __init__(
        self,
        width: int,
        height: int,
        size_sell: int,
        color_1 = tuple,
        color_2 = tuple
    ):
        self.width = width
        self.height = height
        self.size_sell = size_sell
        self.color_1 = color_1
        self.color_2 = color_2
        self.desk = [
            [
                Cell(
                    x=x, y=y,
                    collor = self.color_1 if (row_index + coll_index) % 2 else self.color_2
                )
                for coll_index, x in enumerate(range(0, width, size_sell))
            ]
            for row_index, y in enumerate(range(0, height, size_sell))
        ]


class Cell(GemeParrent):
    """Класс клетки."""

    def __init__(
        self,
        x: int,
        y: int,
        collor: tuple
    ):
        self.x = x
        self.y = y
        self.collor = collor
        self.shapeon = None


class Horse(GemeParrent):
    """Класс фигуры коня."""

    def __init__(
        self,
        x: int,
        y: int,
        dark_side: bool = False
    ):
        self.x = x
        self.y = y
        self.dark_side = dark_side
        self.img = pygame.image.load(os.path.join("img", "horse", "horse_white.jpg"))
        if self.dark_side:
            self.img = pygame.image.load(os.path.join("img", "horse", "horse_black.jpg"))

    def draw(self, surface):
        self.img = pygame.transform.scale(self.img, (SIZE_SELL, SIZE_SELL))
        surface.blit(self.img, (self.x, self.y))
        