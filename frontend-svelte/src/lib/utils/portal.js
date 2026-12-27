/** Move fixed overlays outside the widget's backdrop-filter containing block.
 * @param {HTMLElement} node
 */
export function portal(node) {
  document.body.appendChild(node)
  return {
    destroy() {
      if (node.parentNode === document.body) document.body.removeChild(node)
    },
  }
}
