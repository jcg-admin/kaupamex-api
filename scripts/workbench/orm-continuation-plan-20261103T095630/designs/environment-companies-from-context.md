# `env.company` y `env.companies` leen `allowed_company_ids` del contexto

Unidad `environment-companies-from-context-0485`, registrada como sucesora
en `designs/product-price-currency-fields.md` y nunca incorporada al plan.
La destapa `designs/basemodel-adoption-ir-sequence.md`: `next_by_code` lee
`self.env.company`, y sus llamadores de la referencia fijan la empresa con
`with_company`. Bloquea esa unidad (clase A de
`search-existing-antes-de-construir.md`). Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/orm/environments.py:215-243` (`company`) y `:245-283`
(`companies`):

- con `allowed_company_ids` en el contexto, `company` es la primera y
  `companies` todas; fuera de `sudo`, un id que no está en
  `self.user._get_company_ids()` levanta
  `AccessError("Access to unauthorized or invalid companies.")`;
- sin la clave, `company` cae a `self.user.company_id` y `companies` a
  todas las del usuario.

`with_company` (`odoo19c: odoo/orm/models.py:5991`) sólo escribe esa clave
del contexto; todo su efecto pasa por estas dos propiedades.

## Estado del puerto, medido

`src/orm/environments.py:1158-1183`: `company_id`, `company` y
`companies` leen únicamente el canal de empresas activas
(`get_current_company`/`get_current_companies`), que fijan
`company_scope` y `activate_companies`. `BaseModel.with_company`
(`src/orm/models.py:10345`) escribe `allowed_company_ids` en el contexto
y nadie lo lee: medido, `with_company(c).env.company` devuelve `None`.
El canal cumple el papel del respaldo `self.user.company_id` /
`_get_company_ids()` de la fuente: lo fija la petición con la empresa
activa del usuario.

## Lo que esta unidad hace

1. `company`, `company_id` y `companies` leen primero
   `self.context['allowed_company_ids']` con la comprobación de la fuente
   (fuera de `sudo`, contra `self.user._get_company_ids()`), y sin la clave
   conservan el canal.
2. El mensaje y la excepción son los de la fuente.

Prueba: `tests/unit/orm/test_environment_companies_from_context.py`.

## Ceguera declarada

*Métrica:* la empresa que devuelve `env.company` con y sin la clave.
*Ciega a:* quién más escribe `allowed_company_ids` en un contexto con una
empresa que el usuario no tiene; desde esta unidad eso levanta
`AccessError`, como en la fuente. El gate completo es la medición.

## Símbolos

| Símbolo | Archivo | Fuente |
|---|---|---|
| `Environment._allowed_company_ids` (la comprobación que la fuente repite en las dos propiedades) | `src/orm/environments.py` | `odoo19c: odoo/orm/environments.py:236-241` |
| `Environment.company`, `Environment.company_id` | ídem | `odoo19c: odoo/orm/environments.py:215-243` |
| `Environment.companies` | ídem | `odoo19c: odoo/orm/environments.py:245-283` |

Prueba: `tests/unit/orm/test_environment_companies_from_context.py`.
