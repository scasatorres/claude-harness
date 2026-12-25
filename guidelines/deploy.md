# Pautas de despliegue y seguridad

## Infraestructura

Si un proyecto se despliega en producción, su infraestructura se define con Terraform desde el primer despliegue (proyectos, bases de datos, variables de entorno), sin crear a mano en los paneles lo que Terraform pueda gestionar. El estado y los secretos no van al repositorio. Todo asistente de despliegue guarda las claves de API en el llavero del sistema, para no pedirlas en cada ejecución. Aplicar cambios sigue requiriendo permiso (sección 10).

## Lista de seguridad

Cada punto que aplique entra en el plan como criterio de aceptación con su test o comprobación. El que se descarte se anota con su motivo en las decisiones del proyecto. La revisión de seguridad no cubre DoS, límites de peticiones ni gasto.

- **Base de datos:** la aplicación usa un rol propio sin permisos para modificar el esquema y las migraciones otro; conexión cifrada y consultas parametrizadas.
- **Límite de peticiones:** en lo anónimo (login, registro, invitaciones) y en lo que consuma dinero o cuota, por usuario o IP, con 429. En serverless, contador compartido. Añadir la regla del firewall del proveedor si la incluye.
- **DDoS:** comprobar qué mitiga el proveedor.
- **Gasto:** anotar qué pasa al agotar cada plan. Con un plan o una API de pago por uso, tope de gasto y cuota por usuario antes de desplegar por primera vez lo que lo use.
- **Entradas y llamadas:** tamaño máximo de petición y tiempo máximo en las llamadas externas.
- **Contraseñas:** delegar el login en un proveedor; si hay que guardarlas, argon2id. Nunca en logs.
- **Secretos:** solo en variables de entorno del servidor; nunca en el cliente ni en logs.
