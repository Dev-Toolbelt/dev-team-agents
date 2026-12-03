/**
 * Reports visible interface text written outside the translation catalog: JSX text and visible
 * JSX attributes, native menu labels, notification texts and dialog texts. Files under a
 * baseline prefix (areas not migrated yet) are skipped. Content passed through expressions,
 * technical text (code, pre, kbd) and technical attributes are never reported.
 */

const VISIBLE_ATTRIBUTES = new Set([
  'title', 'placeholder', 'aria-label', 'aria-description', 'aria-placeholder', 'alt', 'label',
  'description', 'helperText', 'tooltip', 'summary', 'heading', 'text', 'caption',
]);
const TECHNICAL_TAGS = new Set(['code', 'pre', 'kbd']);
const NOTIFICATION_KEYS = new Set(['title', 'body', 'subtitle']);
const DIALOG_KEYS = new Set(['title', 'message', 'detail', 'buttons', 'checkboxLabel', 'buttonLabel', 'okLabel']);

const hasLetters = (text) => /\p{L}/u.test(text);

/** The text of a string literal or an expression-free template literal, else undefined. */
function staticText(node) {
  if (!node) return undefined;
  if (node.type === 'Literal' && typeof node.value === 'string') return node.value;
  if (node.type === 'TemplateLiteral' && node.expressions.length === 0) {
    return node.quasis.map((q) => q.value.cooked ?? '').join('');
  }
  return undefined;
}

function propertyName(property) {
  if (property.type !== 'Property') return undefined;
  if (property.key.type === 'Identifier' && !property.computed) return property.key.name;
  if (property.key.type === 'Literal') return String(property.key.value);
  return undefined;
}

function tagName(element) {
  const name = element.openingElement.name;
  return name.type === 'JSXIdentifier' ? name.name : undefined;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: { description: 'Disallow visible interface text written outside the translation catalog' },
    schema: [
      {
        type: 'object',
        properties: {
          baseline: { type: 'object', additionalProperties: { type: 'array', items: { type: 'string' } } },
        },
        additionalProperties: false,
      },
    ],
    messages: {
      untranslated: 'Text "{{text}}" is written outside the translation catalog. Use the catalog translator.',
    },
  },
  create(context) {
    const baseline = context.options[0]?.baseline ?? {};
    const prefixes = Object.values(baseline).flat();
    const relative = context.filename.startsWith(context.cwd)
      ? context.filename.slice(context.cwd.length).replace(/^[\\/]+/, '').replaceAll('\\', '/')
      : context.filename.replaceAll('\\', '/');
    if (prefixes.some((prefix) => relative.startsWith(prefix))) return {};

    const sourceCode = context.sourceCode;
    const report = (node, text, loc) => {
      context.report({ node, loc, messageId: 'untranslated', data: { text: text.trim() } });
    };
    const checkLiteral = (node) => {
      const text = staticText(node);
      if (text !== undefined && hasLetters(text)) report(node, text);
    };

    const checkMenuItems = (array) => {
      if (array?.type !== 'ArrayExpression') return;
      for (const item of array.elements) {
        if (item?.type !== 'ObjectExpression') continue;
        for (const property of item.properties) {
          const name = propertyName(property);
          if (name === 'label') checkLiteral(property.value);
          else if (name === 'submenu') checkMenuItems(property.value);
        }
      }
    };

    const checkOptions = (object, keys) => {
      if (object?.type !== 'ObjectExpression') return;
      for (const property of object.properties) {
        const name = propertyName(property);
        if (name === undefined || !keys.has(name)) continue;
        if (property.value.type === 'ArrayExpression') property.value.elements.forEach((el) => checkLiteral(el));
        else checkLiteral(property.value);
      }
    };

    return {
      JSXText(node) {
        if (!hasLetters(node.value)) return;
        for (let parent = node.parent; parent; parent = parent.parent) {
          if (parent.type === 'JSXElement' && TECHNICAL_TAGS.has(tagName(parent))) return;
        }
        const offset = node.value.search(/\S/);
        const start = sourceCode.getLocFromIndex(node.range[0] + offset);
        report(node, node.value, { start, end: sourceCode.getLocFromIndex(node.range[1]) });
      },
      JSXAttribute(node) {
        if (node.name.type !== 'JSXIdentifier' || !VISIBLE_ATTRIBUTES.has(node.name.name)) return;
        const value = node.value?.type === 'JSXExpressionContainer' ? node.value.expression : node.value;
        checkLiteral(value);
      },
      CallExpression(node) {
        const callee = node.callee;
        if (callee.type !== 'MemberExpression' || callee.property.type !== 'Identifier') return;
        const method = callee.property.name;
        if (method === 'buildFromTemplate' && callee.object.type === 'Identifier' && callee.object.name === 'Menu') {
          checkMenuItems(node.arguments[0]);
        } else if (callee.object.type === 'Identifier' && callee.object.name === 'dialog' && method.startsWith('show')) {
          for (const argument of node.arguments) {
            if (argument.type === 'ObjectExpression') checkOptions(argument, DIALOG_KEYS);
            else checkLiteral(argument);
          }
        }
      },
      NewExpression(node) {
        if (node.callee.type === 'Identifier' && node.callee.name === 'Notification') {
          checkOptions(node.arguments[0], NOTIFICATION_KEYS);
        }
      },
    };
  },
};
