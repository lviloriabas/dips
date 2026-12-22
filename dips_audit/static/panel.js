const uno = selector => document.querySelector(selector);
const archivo = uno('[type=file]');
archivo?.addEventListener('change', () => {
  uno('#nombre').textContent = archivo.files[0]?.name || 'Arrastra el Excel aquí';
  uno('#elegir').textContent = archivo.files.length ? 'Cambiar archivo' : 'o selecciona un archivo';
});

for (const form of document.querySelectorAll('[data-espera]')) {
  form.addEventListener('submit', () => {
    form.querySelector('button').disabled = true;
    const mensaje = document.createElement('p');
    mensaje.setAttribute('role', 'status');
    mensaje.textContent = form.dataset.espera;
    form.append(mensaje);
  });
}
window.addEventListener('pageshow', () => {
  document.querySelectorAll('button:disabled').forEach(b => b.disabled = false);
  document.querySelectorAll('[role=status]').forEach(e => e.remove());
});

function filtrar() {
  const texto = uno('#buscar').value.trim().toLowerCase();
  const estado = uno('#estado').value;
  let n = 0;
  for (const fila of uno('#reglas').rows) {
    fila.hidden = !fila.textContent.toLowerCase().includes(texto) ||
      (estado !== '' && estado !== fila.lastElementChild.textContent);
    if (!fila.hidden) n++;
  }
  uno('#cantidad').textContent = n + ' reglas';
}
if (uno('#buscar')) {
  uno('#buscar').addEventListener('input', filtrar);
  uno('#estado').addEventListener('change', filtrar);
  filtrar();
}

const dialogo = uno('dialog');
uno('#cerrar').onclick = () => dialogo.close();
for (const boton of document.querySelectorAll('[data-detalle]')) {
  boton.onclick = async () => {
    const contenido = uno('#contenido');
    contenido.replaceChildren(boton.nextElementSibling.content.cloneNode(true));
    const lista = document.createElement('div');
    contenido.append(lista);
    lista.textContent = 'Cargando…';
    dialogo.showModal();
    try {
      const respuesta = await fetch(boton.dataset.detalle);
      if (!respuesta.ok) throw new Error();
      const datos = await respuesta.json();
      lista.textContent = datos.length ? '' : 'Sin hallazgos.';
      for (const h of datos) {
        const titulo = document.createElement('strong');
        titulo.textContent = [h['Auditoría'], h.Severidad, h['Código']].join(' · ');
        const detalle = document.createElement('p');
        detalle.textContent = h.Detalle;
        lista.append(titulo, detalle);
      }
    } catch {
      lista.textContent = 'No se pudieron consultar los hallazgos. Vuelve a abrir el detalle.';
    }
  };
}
