/**
 * Reports visible interface text written outside the translation catalog.
 *
 * Seen: JSX text; string, template, ternary and logical-branch values in JSX expression
 * children and in visible JSX attributes; visible-text keys in object literals under
 * src/renderer and src/main; native menu, tray, notification and dialog texts; toast helper
 * arguments. Not seen: letterless text, single tokens that are paths or identifiers, product
 * names (src/shared/i18n/productNames.json), technical tags (code, pre, kbd), technical
 * attributes, and files under a baseline prefix (areas not migrated yet).
 *
 * Also seen: a string or template literal returned from a function whose name ends in
 * `Problem`, `Message` or `Error`. Programmer-error guards are exempt through the
 * `programmerErrors` option (app/i18n-programmer-errors.json); an entry whose function no
 * longer exists in its file is reported.
 */

import { readFileSync } from 'node:fs';

const PRODUCT_NAMES = new Set(
  JSON.parse(readFileSync(new URL('../src/shared/i18n/productNames.json', import.meta.url), 'utf8')).names,
);

const VISIBLE_ATTRIBUTES = new Set([
  'title', 'placeholder', 'aria-label', 'aria-description', 'aria-placeholder', 'alt', 'label',
  'description', 'helperText', 'tooltip', 'summary', 'heading', 'text', 'caption',
]);
const TEXT_KEYS = new Set(['label', 'help', 'title', 'description', 'message', 'placeholder', 'hint', 'detail', 'note']);
const TECHNICAL_TAGS = new Set(['code', 'pre', 'kbd']);
const NOTIFICATION_KEYS = new Set(['title', 'body', 'subtitle']);
const DIALOG_KEYS = new Set(['title', 'message', 'detail', 'buttons', 'checkboxLabel', 'buttonLabel', 'okLabel']);
const NATIVE_TEXT_SETTERS = new Set(['setToolTip', 'setTitle']);
const TOAST_HELPER = /^toast[A-Z]\w*$/;
const TOAST_METHODS = new Set(['error', 'success', 'message', 'warning', 'info', 'loading']);

const RETURNING_NAME = /(Problem|Message|Error)$/;

/** A returned single lowercase word is a code the caller maps to text (`'empty'`, `'required'`), not prose. */
const CODE_WORD = /^[a-z]+$/;

const hasLetters = (text) => /\p{L}/u.test(text);

/** A single token holding a path or identifier punctuation, a kebab-case id or a dot-prefixed file extension is a technical value, not prose. */
const isTechnicalToken = (text) =>
  /^\S+$/.test(text) &&
  (/[/\\_:#@]|\w\.\w/.test(text) || /^[a-z0-9]+(-[a-z0-9]+)+$/.test(text) || /^\.\w+$/.test(text));

function isUserText(text) {
  const trimmed = text.trim();
  return hasLetters(trimmed) && !PRODUCT_NAMES.has(trimmed) && !isTechnicalToken(trimmed);
}

/** The text of a string literal or a template literal (expressions shown as an ellipsis). */
function staticText(node) {
  if (node.type === 'Literal' && typeof node.value === 'string') return node.value;
  if (node.type === 'TemplateLiteral') return node.quasis.map((q) => q.value.cooked ?? '').join('…');
  return undefined;
}

/** Every literal that can become the visible text of an expression: branches of ternaries and logicals. */
function textNodes(node) {
  if (!node) return [];
  switch (node.type) {
    case 'Literal':
    case 'TemplateLiteral':
      return staticText(node) === undefined ? [] : [node];
    case 'ConditionalExpression':
      return [...textNodes(node.consequent), ...textNodes(node.alternate)];
    case 'LogicalExpression':
      return [...(node.operator === '&&' ? [] : textNodes(node.left)), ...textNodes(node.right)];
    case 'TSAsExpression':
    case 'TSNonNullExpression':
    case 'TSSatisfiesExpression':
      return textNodes(node.expression);
    default:
      return [];
  }
}

const FUNCTION_TYPES = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);

/** The name a function is known by: its declaration, the variable, property or method it is assigned to. */
function functionName(fn) {
  if (fn.type === 'FunctionDeclaration') return fn.id?.name;
  const parent = fn.parent;
  if (parent?.type === 'VariableDeclarator' && parent.id.type === 'Identifier') return parent.id.name;
  if ((parent?.type === 'Property' || parent?.type === 'MethodDefinition') && !parent.computed && parent.key.type === 'Identifier') {
    return parent.key.name;
  }
  return undefined;
}

function enclosingFunction(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (FUNCTION_TYPES.has(parent.type)) return parent;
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

const isDialogObject = (object) =>
  (object.type === 'Identifier' && object.name === 'dialog') ||
  (object.type === 'MemberExpression' && object.property.type === 'Identifier' && object.property.name === 'dialog');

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
          programmerErrors: {
            type: 'array',
            items: {
              type: 'object',
              properties: { file: { type: 'string' }, function: { type: 'string' }, reason: { type: 'string' } },
              required: ['file', 'function', 'reason'],
              additionalProperties: false,
            },
          },
        },
        additionalProperties: false,
      },
    ],
    messages: {
      untranslated: 'Text "{{text}}" is written outside the translation catalog. Use the catalog translator.',
      untranslatedReturned:
        'Text "{{text}}" is returned by {{name}}() outside the translation catalog. Use the catalog translator, or list the function in i18n-programmer-errors.json when its text is a programmer error.',
      staleProgrammerError:
        'i18n-programmer-errors.json lists "{{name}}" for this file, but no function with that name exists in it. Remove the entry.',
    },
  },
  create(context) {
    const baseline = context.options[0]?.baseline ?? {};
    const programmerErrors = context.options[0]?.programmerErrors ?? [];
    const prefixes = Object.values(baseline).flat();
    const relative = context.filename.startsWith(context.cwd)
      ? context.filename.slice(context.cwd.length).replace(/^[\\/]+/, '').replaceAll('\\', '/')
      : context.filename.replaceAll('\\', '/');
    if (prefixes.some((prefix) => relative.startsWith(prefix))) return {};

    const exemptNames = new Set(programmerErrors.filter((entry) => entry.file === relative).map((entry) => entry.function));
    const definedNames = new Set();

    const inUiSources = relative.startsWith('src/renderer/') || relative.startsWith('src/main/');
    const sourceCode = context.sourceCode;
    const reported = new Set();

    const report = (node, text, loc, returnedBy) => {
      if (reported.has(node)) return;
      reported.add(node);
      const data = { text: text.trim(), name: returnedBy };
      context.report({ node, loc, messageId: returnedBy === undefined ? 'untranslated' : 'untranslatedReturned', data });
    };
    const checkExpression = (expression) => {
      for (const node of textNodes(expression)) {
        const text = staticText(node);
        if (text !== undefined && isUserText(text)) report(node, text);
      }
    };
    const insideTechnicalTag = (node) => {
      for (let parent = node.parent; parent; parent = parent.parent) {
        if (parent.type === 'JSXElement' && TECHNICAL_TAGS.has(tagName(parent))) return true;
      }
      return false;
    };

    const checkMenuItems = (array) => {
      if (array?.type !== 'ArrayExpression') return;
      for (const item of array.elements) {
        if (item?.type !== 'ObjectExpression') continue;
        for (const property of item.properties) {
          const name = propertyName(property);
          if (name === 'label') checkExpression(property.value);
          else if (name === 'submenu') checkMenuItems(property.value);
        }
      }
    };
    const checkOptions = (object, keys) => {
      if (object?.type !== 'ObjectExpression') return;
      for (const property of object.properties) {
        const name = propertyName(property);
        if (name === undefined || !keys.has(name)) continue;
        if (property.value.type === 'ArrayExpression') property.value.elements.forEach((el) => checkExpression(el));
        else checkExpression(property.value);
      }
    };

    const checkReturned = (expression, fn) => {
      const name = fn && functionName(fn);
      if (name === undefined || !RETURNING_NAME.test(name) || exemptNames.has(name)) return;
      for (const node of textNodes(expression)) {
        const text = staticText(node);
        if (text !== undefined && isUserText(text) && !CODE_WORD.test(text.trim())) report(node, text, undefined, name);
      }
    };
    const noteFunction = (fn) => {
      const name = functionName(fn);
      if (name !== undefined) definedNames.add(name);
      if (fn.type === 'ArrowFunctionExpression' && fn.body.type !== 'BlockStatement') checkReturned(fn.body, fn);
    };

    return {
      FunctionDeclaration: noteFunction,
      FunctionExpression: noteFunction,
      ArrowFunctionExpression: noteFunction,
      ReturnStatement(node) {
        if (node.argument) checkReturned(node.argument, enclosingFunction(node));
      },
      'Program:exit'(node) {
        for (const name of exemptNames) {
          if (!definedNames.has(name)) context.report({ node, loc: { line: 1, column: 0 }, messageId: 'staleProgrammerError', data: { name } });
        }
      },
      JSXText(node) {
        if (!isUserText(node.value) || insideTechnicalTag(node)) return;
        const offset = node.value.search(/\S/);
        const start = sourceCode.getLocFromIndex(node.range[0] + offset);
        report(node, node.value, { start, end: sourceCode.getLocFromIndex(node.range[1]) });
      },
      JSXExpressionContainer(node) {
        const parent = node.parent;
        if (parent.type !== 'JSXElement' && parent.type !== 'JSXFragment') return;
        if (insideTechnicalTag(node)) return;
        checkExpression(node.expression);
      },
      JSXAttribute(node) {
        if (node.name.type !== 'JSXIdentifier' || !VISIBLE_ATTRIBUTES.has(node.name.name)) return;
        const value = node.value?.type === 'JSXExpressionContainer' ? node.value.expression : node.value;
        checkExpression(value);
      },
      Property(node) {
        if (!inUiSources || !TEXT_KEYS.has(propertyName(node) ?? '')) return;
        checkExpression(node.value);
      },
      CallExpression(node) {
        const callee = node.callee;
        if (callee.type === 'Identifier' && TOAST_HELPER.test(callee.name)) {
          node.arguments.forEach((argument) => checkExpression(argument));
          return;
        }
        if (callee.type !== 'MemberExpression' || callee.property.type !== 'Identifier') return;
        const method = callee.property.name;
        if (callee.object.type === 'Identifier' && callee.object.name === 'toast' && TOAST_METHODS.has(method)) {
          checkExpression(node.arguments[0]);
        } else if (method === 'buildFromTemplate' && callee.object.type === 'Identifier' && callee.object.name === 'Menu') {
          checkMenuItems(node.arguments[0]);
        } else if (NATIVE_TEXT_SETTERS.has(method)) {
          checkExpression(node.arguments[0]);
        } else if (isDialogObject(callee.object) && method.startsWith('show')) {
          for (const argument of node.arguments) {
            if (argument.type === 'ObjectExpression') checkOptions(argument, DIALOG_KEYS);
            else checkExpression(argument);
          }
        }
      },
      NewExpression(node) {
        if (node.callee.type !== 'Identifier') return;
        if (node.callee.name === 'Notification') checkOptions(node.arguments[0], NOTIFICATION_KEYS);
        else if (node.callee.name === 'MenuItem') checkOptions(node.arguments[0], new Set(['label']));
      },
    };
  },
};
