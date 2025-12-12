document.addEventListener("DOMContentLoaded", () => {
    console.log("SISARM cargado");
});

// === MODAL "VER DETALLES" PARA ARANCELES ===
document.addEventListener("DOMContentLoaded", function () {
    const overlay = document.getElementById("detalle-overlay");
    if (!overlay) return;  // por si esta página no tiene el modal


    const spanCodigo        = document.getElementById("det-codigo");
    const spanDescripcion   = document.getElementById("det-descripcion");
    const spanGa            = document.getElementById("det-ga");
    const spanIehd          = document.getElementById("det-iehd");
    const spanUnidad        = document.getElementById("det-unidad");
    const spanFrontera      = document.getElementById("det-frontera");
    const spanTipoDoc       = document.getElementById("det-tipo-doc");
    const spanEntidad       = document.getElementById("det-entidad");
    const spanDispLegal     = document.getElementById("det-disp-legal");
    const spanDocumento     = document.getElementById("det-documento");
    const spanObservaciones = document.getElementById("det-observaciones");

    function abrirModalDesdeBoton(btn) {
        spanCodigo.textContent        = btn.dataset.codigo;
        spanDescripcion.textContent   = btn.dataset.descripcion;
        spanGa.textContent            = btn.dataset.ga;
        spanIehd.textContent          = btn.dataset.iehd;
        spanUnidad.textContent        = btn.dataset.unidad;
        spanFrontera.textContent      = btn.dataset.frontera;
        spanTipoDoc.textContent       = btn.dataset["tipoDoc"];
        spanEntidad.textContent       = btn.dataset.entidad;
        spanDispLegal.textContent     = btn.dataset.dispLegal;
        spanDocumento.textContent     = btn.dataset.documento;
        spanObservaciones.textContent = btn.dataset.observaciones;

        overlay.classList.remove("oculto");
    }

    // Escuchar clicks en todos los botones "Ver detalles"
    // === BOTONES "VER DETALLES" (abrir modal + registrar en historial) ===
document.querySelectorAll(".link-detalle").forEach(function (btn) {
    btn.addEventListener("click", function () {

        // 1) Abrir el modal con los datos del arancel
        abrirModalDesdeBoton(btn);

        // 2) Registrar esta consulta en el historial (backend Flask)
        fetch("/registrar_busqueda", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest"
            },
            body: JSON.stringify({
                // Lo que espera tu ruta registrar_busqueda
                codigo: btn.dataset.codigo,
                descripcion: btn.dataset.descripcion
            })
        })
        .then(function (resp) {
            if (!resp.ok) {
                console.error("Error HTTP al registrar búsqueda:", resp.status);
                return null;
            }
            return resp.json();
        })
        .then(function (data) {
            if (data && !data.ok) {
                console.warn("El servidor respondió pero no se guardó:", data);
            }
        })
        .catch(function (err) {
            console.error("Error de red al registrar búsqueda:", err);
        });
    });
});


        // Botón cerrar redondo (X)
    const closeBtn = document.getElementById("detalle-close-round");
    if (closeBtn) {
        closeBtn.addEventListener("click", function () {
            overlay.classList.add("oculto");
        });
    }

    // ⭐ BOTÓN AÑADIR A FAVORITOS
    document.getElementById("detalle-favorito").addEventListener("click", function () {
        // Usamos los mismos spans que ya se llenan al abrir el modal
        const codigo = spanCodigo.textContent.trim();
        const descripcion = spanDescripcion.textContent.trim();

        // Enviar al backend con fetch
        fetch("/despachante/favoritos/agregar", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest"
            },
            body: JSON.stringify({
                codigo_subpartida: codigo,
                descripcion_subpartida: descripcion
            })
        })
        .then(respuesta => respuesta.json())
        .then(data => {
            console.log("Respuesta favoritos:", data);
            alert(data.mensaje || "Operación realizada.");
        })
        .catch(error => {
            console.error("Error al guardar favorito:", error);
            alert("No se pudo guardar el favorito. Intenta de nuevo.");
        });
    });



    // Cerrar si se hace click fuera de la caja blanca
    overlay.addEventListener("click", function (e) {
        if (e.target === overlay) {
            overlay.classList.add("oculto");
        }
    });
});

// === TABS DE CLASIFICACIÓN (Capítulos / Partidas / Subpartidas) ===
document.addEventListener("DOMContentLoaded", function () {
    const tabButtons = document.querySelectorAll(".clasif-tab-btn");
    const panels = document.querySelectorAll(".clasif-panel");

    if (!tabButtons.length || !panels.length) {
        return; // Esta página no tiene clasificación
    }

    tabButtons.forEach(function (btn) {
        btn.addEventListener("click", function () {
            const tab = btn.dataset.tab;

            // Activar botón
            tabButtons.forEach(function (b) {
                b.classList.remove("active");
            });
            btn.classList.add("active");

            // Mostrar solo el panel correspondiente
            panels.forEach(function (panel) {
                if (panel.dataset.tab === tab) {
                    panel.classList.add("active");
                } else {
                    panel.classList.remove("active");
                }
            });
        });
    });
});
// Favoritos: abrir modal, quitar favorito (desde modal o botón rápido)
document.addEventListener("DOMContentLoaded", function () {

    // seleccionar elementos
    const favOverlay = document.getElementById("fav-detalle-overlay");
    const favClose = document.getElementById("fav-close");
    const favCodigo = document.getElementById("fav-codigo");
    const favDescripcion = document.getElementById("fav-descripcion");
    const favGa = document.getElementById("fav-ga");
    const favIehd = document.getElementById("fav-iehd");
    const favUnidad = document.getElementById("fav-unidad");
    const favControl = document.getElementById("fav-control");
    const favTipoDoc = document.getElementById("fav-tipodoc");
    const favEntidad = document.getElementById("fav-entidad");
    const favDisp = document.getElementById("fav-disp");
    const favDocumento = document.getElementById("fav-documento");
    const favObs = document.getElementById("fav-observaciones");
    const favQuitarBtn = document.getElementById("fav-quitar");
    const listaFavoritos = document.getElementById("favoritos-list");

    if (!listaFavoritos) return; // nada que hacer si no existe

    // Helper: abrir modal y rellenar campos
    function abrirModalConDatos(datos) {
        favCodigo.textContent = datos.codigo || '';
        favDescripcion.textContent = datos.descripcion || '';
        favGa.textContent = datos.ga || '';
        favIehd.textContent = datos.iehd || '';
        favUnidad.textContent = datos.unidad || '';
        favControl.textContent = datos.control || '';
        favTipoDoc.textContent = datos.tipo_documento || '';
        favEntidad.textContent = datos.entidad || '';
        favDisp.textContent = datos.disp_legal || '';
        favDocumento.textContent = datos.documento || '';
        favObs.textContent = datos.observaciones || '';

        favOverlay.style.display = "";
        favOverlay.classList.remove("oculto");
    }

    // Cerrar modal
    function cerrarModalFav() {
        favOverlay.classList.add("oculto");
        favOverlay.style.display = "none";
    }

    // Añadir listeners a botones de abrir modal
    listaFavoritos.querySelectorAll(".fav-open-btn").forEach(function(btn) {
        btn.addEventListener("click", function (e) {
            const datos = {
                codigo: btn.dataset.codigo,
                descripcion: btn.dataset.descripcion,
                ga: btn.dataset.ga,
                iehd: btn.dataset.iehd,
                unidad: btn.dataset.unidad,
                control: btn.dataset.control,
                tipo_documento: btn.dataset.tipo_documento,
                entidad: btn.dataset.entidad,
                disp_legal: btn.dataset.disp_legal,
                documento: btn.dataset.documento,
                observaciones: btn.dataset.observaciones
            };
            abrirModalConDatos(datos);

            // Guardar el código en el botón quitar (atributo)
            favQuitarBtn.dataset.codigo = datos.codigo;
        });
    });

    // Botón cerrar
    if (favClose) {
        favClose.addEventListener("click", function () {
            cerrarModalFav();
        });
    }

    // Cerrar si hace click fuera del modal
    if (favOverlay) {
        favOverlay.addEventListener("click", function (e) {
            if (e.target === favOverlay) cerrarModalFav();
        });
    }

    // Acción: quitar favorito desde modal (botón)
    if (favQuitarBtn) {
        favQuitarBtn.addEventListener("click", function () {
            const codigo = favQuitarBtn.dataset.codigo;
            if (!codigo) return;

            fetch("/despachante/favoritos/quitar", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: JSON.stringify({ codigo_subpartida: codigo })
            })
            .then(res => res.json())
            .then(data => {
                if (data && data.ok) {
                    // Remover el elemento de la lista en la UI
                    const item = listaFavoritos.querySelector(`[data-codigo='${CSS.escape(codigo)}']`);
                    // Si no hay item con data-codigo en el li padre, buscamos por botón quick remove
                    if (item) {
                        item.remove();
                    } else {
                        // alternativa: buscar li que contenga el botón con ese data-codigo
                        const btnRem = listaFavoritos.querySelector(`.fav-quick-remove[data-codigo='${CSS.escape(codigo)}']`);
                        if (btnRem) btnRem.closest("li").remove();
                    }
                    alert(data.mensaje || "Favorito eliminado.");
                    cerrarModalFav();
                } else {
                    alert(data.mensaje || "No se pudo eliminar el favorito.");
                }
            })
            .catch(err => {
                console.error("Error quitar favorito:", err);
                alert("Error de red. Intenta de nuevo.");
            });
        });
    }

    // Acción: quitar favorito rápido desde la lista (sin abrir modal)
    listaFavoritos.querySelectorAll(".fav-quick-remove").forEach(function(btn) {
        btn.addEventListener("click", function (e) {
            const codigo = btn.dataset.codigo;
            if (!codigo) return;

            if (!confirm("¿Quitar este arancel de tus favoritos?")) return;

            fetch("/despachante/favoritos/quitar", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: JSON.stringify({ codigo_subpartida: codigo })
            })
            .then(res => res.json())
            .then(data => {
                if (data && data.ok) {
                    // remover fila
                    btn.closest("li").remove();
                } else {
                    alert(data.mensaje || "No se pudo eliminar.");
                }
            })
            .catch(err => {
                console.error("Error quitar favorito:", err);
                alert("Error de red. Intenta de nuevo.");
            });
        });
    });

});
// Favoritos: quitar y abrir modal (si no lo pegaste aún)
document.addEventListener("DOMContentLoaded", function () {
    const listaFavoritos = document.getElementById("favoritos-list");
    const favOverlay = document.getElementById("fav-detalle-overlay");
    const favClose = document.getElementById("fav-close");
    const favQuitarBtn = document.getElementById("fav-quitar");

    if (!listaFavoritos) return;

    function abrirModal(datos) {
        document.getElementById("fav-codigo").textContent = datos.codigo || "";
        document.getElementById("fav-descripcion").textContent = datos.descripcion || "";
        document.getElementById("fav-ga").textContent = datos.ga || "";
        document.getElementById("fav-iehd").textContent = datos.iehd || "";
        document.getElementById("fav-unidad").textContent = datos.unidad || "";
        document.getElementById("fav-control").textContent = datos.control || "";
        document.getElementById("fav-tipodoc").textContent = datos.tipo_documento || "";
        document.getElementById("fav-entidad").textContent = datos.entidad || "";
        document.getElementById("fav-disp").textContent = datos.disp_legal || "";
        document.getElementById("fav-documento").textContent = datos.documento || "";
        document.getElementById("fav-observaciones").textContent = datos.observaciones || "";

        // guardar código en el botón quitar del modal
        if (favQuitarBtn) favQuitarBtn.dataset.codigo = datos.codigo || "";

        favOverlay.style.display = "";
        favOverlay.classList.remove("oculto");
    }

    function cerrarModal() {
        if (favOverlay) {
            favOverlay.classList.add("oculto");
            favOverlay.style.display = "none";
        }
    }

    // abrir modal al click
    listaFavoritos.querySelectorAll(".fav-open-btn").forEach(function(btn) {
        btn.addEventListener("click", function () {
            const datos = {
                codigo: btn.dataset.codigo,
                descripcion: btn.dataset.descripcion,
                ga: btn.dataset.ga,
                iehd: btn.dataset.iehd,
                unidad: btn.dataset.unidad,
                control: btn.dataset.control,
                tipo_documento: btn.dataset.tipo_documento,
                entidad: btn.dataset.entidad,
                disp_legal: btn.dataset.disp_legal,
                documento: btn.dataset.documento,
                observaciones: btn.dataset.observaciones
            };
            abrirModal(datos);
        });
    });

    // cerrar modal
    if (favClose) favClose.addEventListener("click", cerrarModal);
    if (favOverlay) favOverlay.addEventListener("click", function(e) {
        if (e.target === favOverlay) cerrarModal();
    });

    // función de quitar favorito (llama al backend)
    function quitarFavoritoEnBackend(codigo, onDone) {
        fetch("/despachante/favoritos/quitar", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest"
            },
            body: JSON.stringify({ codigo_subpartida: codigo })
        })
        .then(r => r.json())
        .then(data => {
            if (data && data.ok) {
                onDone && onDone(null, data);
            } else {
                onDone && onDone(new Error(data ? data.mensaje : "Error"));
            }
        })
        .catch(err => onDone && onDone(err));
    }

    // botón quitar rápido en la lista
    listaFavoritos.querySelectorAll(".fav-quick-remove").forEach(function(btn) {
        btn.addEventListener("click", function () {
            const codigo = btn.dataset.codigo;
            if (!codigo) return;
            if (!confirm("¿Quitar este arancel de tus favoritos?")) return;

            quitarFavoritoEnBackend(codigo, function(err, data) {
                if (!err) {
                    // eliminar li
                    const li = btn.closest("li");
                    if (li) li.remove();
                } else {
                    alert("No se pudo eliminar: " + (err.message || err));
                }
            });
        });
    });

    // botón quitar dentro del modal
    if (favQuitarBtn) {
        favQuitarBtn.addEventListener("click", function () {
            const codigo = favQuitarBtn.dataset.codigo;
            if (!codigo) return;
            if (!confirm("Quitar este arancel de tus favoritos?")) return;

            quitarFavoritoEnBackend(codigo, function(err, data) {
                if (!err) {
                    // quitar elemento en la lista
                    const li = listaFavoritos.querySelector(`li[data-codigo='${CSS.escape(codigo)}']`);
                    if (li) li.remove();
                    cerrarModal();
                } else {
                    alert("No se pudo eliminar: " + (err.message || err));
                }
            });
        });
    }
});
