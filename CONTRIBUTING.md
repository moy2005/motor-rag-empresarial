# Cómo contribuir

## Commits

Se usa [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/). Los mensajes se escriben en español.

```text
tipo(área): qué cambia, en presente y en minúsculas

Por qué cambia, si no es evidente. Líneas de hasta 72 caracteres.

Refs: #12
```

### Tipos

| Tipo | Cuándo | Ejemplo |
|---|---|---|
| `feat` | Función nueva para quien usa el sistema | `feat(chat): mostrar citas con la página de origen` |
| `fix` | Corrección de un error | `fix(library): rechazar PDF protegidos con contraseña` |
| `docs` | Solo documentación | `docs(adr): registrar la decisión sobre la IA` |
| `test` | Solo pruebas | `test(access): impedir leer documentos de otro departamento` |
| `refactor` | Cambio interno sin cambiar el comportamiento | `refactor(retrieval): separar la consulta híbrida` |
| `perf` | Mejora de rendimiento | `perf(retrieval): índice HNSW parcial por modelo` |
| `style` | Formato, sin cambio de lógica | `style: aplicar formato de Ruff` |
| `build` | Dependencias, Docker | `build: agregar pgvector al compose` |
| `ci` | Revisiones automáticas | `ci: ejecutar pruebas en cada push` |
| `chore` | Mantenimiento que no encaja arriba | `chore: limpiar archivos temporales` |
| `revert` | Deshacer un commit anterior | `revert: feat(chat): mostrar citas` |

### Áreas

Coinciden con los módulos: `access`, `ai`, `audit`, `chat`, `evaluation`, `identity`, `ingestion`, `insights`, `library`, `retrieval`, `shared`, `ui`. Para cambios generales se omite el área.

### Reglas

- Un commit por cambio lógico. Nada de "avances" o "cambios varios".
- Título de máximo 72 caracteres, sin punto final.
- Cada commit deja el proyecto funcionando: pruebas en verde.
- Un cambio incompatible lleva `!` y explica la migración en el cuerpo:

  ```text
  feat(api)!: paginar documentos por cursor

  BREAKING CHANGE: el parámetro page se reemplaza por cursor.
  ```

- Nunca se suben secretos, documentos reales ni el archivo `.env`.

## Ramas

Se usa **GitHub Flow**: `main` siempre funcional y una rama corta por cambio. Se descartó Git Flow (`develop`, `release/*`, `hotfix/*`) porque hay una sola versión en producción, una sola persona desarrollando y publicación automática desde `main`.

| Rama | Uso |
|---|---|
| `main` | Siempre funcional. Solo recibe cambios por pull request desde la fase 1 |
| `feat/<tema>` | Función nueva, por ejemplo `feat/chat-citas` |
| `fix/<tema>` | Corrección |
| `docs/<tema>`, `chore/<tema>` | Documentación y mantenimiento |

Un pull request se fusiona con **squash** cuando CI está en verde. El título del pull request sigue las mismas reglas que un commit, porque se convierte en el commit final.

## Versiones

Se usa [Versionado Semántico](https://semver.org/lang/es/): `MAYOR.MENOR.PARCHE`.

| Sube | Cuándo |
|---|---|
| MAYOR | Un cambio incompatible para quien usa o instala el sistema |
| MENOR | Funciones nuevas compatibles |
| PARCHE | Correcciones compatibles |

Mientras la versión sea `0.x`, el sistema está en construcción y puede cambiar sin aviso.

### Una versión por fase

| Al cerrar | Versión |
|---|---|
| Fase 0 | Sin versión: solo documentación |
| Fase 1 a 9 | `v0.<fase>.0`, por ejemplo `v0.1.0` |
| Fase 7 | `v0.7.0`, primera versión completa para mostrar |
| Fase 10 | `v1.0.0`, lanzamiento |

Una corrección entre fases sube el parche: `v0.3.1`.

### Publicar una versión

1. Actualizar [CHANGELOG.md](CHANGELOG.md): mover lo de "Sin publicar" a la versión nueva, con su fecha.
2. Hacer commit: `chore(release): v0.1.0`.
3. Crear la etiqueta anotada y subirla:

   ```powershell
   git tag -a v0.1.0 -m "v0.1.0: cimientos"
   ```

   ```powershell
   git push origin v0.1.0
   ```

4. Crear la Release en GitHub desde esa etiqueta, con las notas del changelog.

Desde la fase 1, el changelog se genera a partir de los commits con `git-cliff`.
