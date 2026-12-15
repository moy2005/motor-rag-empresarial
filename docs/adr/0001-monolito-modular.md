# 0001. Monolito modular

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

Equipo de una persona, un solo producto y una carga pesada concreta: la ingesta.

## Decisión

Un solo proyecto Django dividido en módulos con puertos y adaptadores en los bordes. Cada módulo expone `api.py`; `import-linter` impide saltarse los límites.

## Alternativas

- **Microservicios:** agregan red, despliegues y consistencia distribuida sin un beneficio actual.
- **Django tradicional sin límites:** más rápido al inicio, pero mezcla permisos, IA e interfaz.

## Consecuencias

- Un despliegue y transacciones simples.
- Exige disciplina, verificada en CI.
- Un módulo podría extraerse después, porque su frontera ya existe.
