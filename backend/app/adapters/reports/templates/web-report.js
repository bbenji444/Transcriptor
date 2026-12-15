/*
 * El script del reporte HTML del transcriptor (F5). Va dentro del archivo y
 * la política de contenido solo deja correr este (por su huella).
 *
 * En cada audio:
 * - «Buscar en el texto» deja solo los renglones que dicen lo que se
 *   escribe (sin acentos ni mayúsculas) y lo marca. Se compara solo lo
 *   dicho (el <p>), lo mismo que se marca: ni la hora ni el hablante, ni
 *   quién corrigió el renglón (F7, parte 2), que va escondido a la vista
 *   para el lector de pantalla;
 * - los botones de cada tema prenden o apagan sus palabras resaltadas;
 * - tocar un hallazgo (desde la F7 también un tema para la fiscalía, una
 *   posible clave o un lugar u hora mencionados) lleva a su renglón y lo
 *   ilumina un momento.
 *
 * Solo lee y escribe texto (textContent) y clases: no arma HTML.
 */
(function () {
  "use strict";

  // Cuánto dura la luz del renglón al que se salta (como .tr-seg.flash).
  var FLASH_MS = 1600;

  function fold(text) {
    return text
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase();
  }

  // Quita las marcas de una búsqueda anterior y deja el texto como estaba.
  function clearHits(root) {
    root.querySelectorAll(".tr-hit").forEach(function (hit) {
      var parent = hit.parentNode;
      parent.replaceChild(document.createTextNode(hit.textContent), hit);
      parent.normalize();
    });
  }

  // Marca cada aparición de la búsqueda en los textos sueltos del renglón.
  function markHits(line, wanted) {
    var walker = document.createTreeWalker(line.querySelector("p"), NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) {
      nodes.push(walker.currentNode);
    }
    nodes.forEach(function (node) {
      var text = node.textContent;
      // Sin acentos cada letra sigue en su lugar: NFD agrega marcas que se
      // quitan, así que se busca letra por letra en la versión doblada.
      var folded = Array.prototype.map.call(text, fold).join("");
      if (folded.length !== text.length) {
        return;
      }
      var at = folded.indexOf(wanted);
      if (at < 0) {
        return;
      }
      var fragment = document.createDocumentFragment();
      var cursor = 0;
      while (at >= 0) {
        fragment.appendChild(document.createTextNode(text.slice(cursor, at)));
        var hit = document.createElement("span");
        hit.className = "tr-hit";
        hit.textContent = text.slice(at, at + wanted.length);
        fragment.appendChild(hit);
        cursor = at + wanted.length;
        at = folded.indexOf(wanted, cursor);
      }
      fragment.appendChild(document.createTextNode(text.slice(cursor)));
      node.parentNode.replaceChild(fragment, node);
    });
  }

  function search(audio, input, counter) {
    var wanted = fold(input.value.trim());
    var lines = audio.querySelectorAll("[data-line]");
    var shown = 0;
    clearHits(audio);
    lines.forEach(function (line) {
      var said = line.querySelector("p");
      var match = !wanted || (said !== null && fold(said.textContent).indexOf(wanted) >= 0);
      line.hidden = !match;
      if (match) {
        shown += 1;
        if (wanted) {
          markHits(line, wanted);
        }
      }
    });
    counter.textContent = wanted
      ? shown === 1
        ? "1 renglón"
        : shown + " renglones"
      : "";
  }

  function toggleTopic(audio, button) {
    var on = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", on ? "true" : "false");
    audio.querySelectorAll(".tr-mark").forEach(function (mark) {
      if (mark.dataset.topic === button.dataset.topic) {
        mark.classList.toggle("off", !on);
      }
    });
  }

  function goTo(audio, id) {
    var line = document.getElementById(id);
    if (!line) {
      return;
    }
    if (line.hidden) {
      var input = audio.querySelector("[data-search]");
      input.value = "";
      search(audio, input, audio.querySelector("[data-count]"));
    }
    line.scrollIntoView({ behavior: "smooth", block: "center" });
    line.classList.add("flash");
    window.setTimeout(function () {
      line.classList.remove("flash");
    }, FLASH_MS);
  }

  document.querySelectorAll("[data-audio]").forEach(function (audio) {
    var input = audio.querySelector("[data-search]");
    var counter = audio.querySelector("[data-count]");
    if (input && counter) {
      input.addEventListener("input", function () {
        search(audio, input, counter);
      });
    }
    audio.querySelectorAll(".tr-topic-toggle").forEach(function (button) {
      button.addEventListener("click", function () {
        toggleTopic(audio, button);
      });
    });
    audio.querySelectorAll("[data-goto]").forEach(function (button) {
      button.addEventListener("click", function () {
        goTo(audio, button.dataset.goto);
      });
    });
  });
})();
