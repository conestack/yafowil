from node.utils import UNSET
from yafowil.base import ExtractionError
from yafowil.base import factory
from yafowil.tests import YafowilTestCase
from yafowil.tsf import _
from yafowil.utils import EMPTY_VALUE
from yafowil.utils import Tag
import io
import json
import lxml.etree as etree


VALUES = ('a"b', "a'b", '<b>x</b>', 'a&b', '&amp;', '&lt;', '"', "'")
INPUT_BLUEPRINTS = ('text', 'hidden', 'email', 'url', 'search')
DISPLAY_BLUEPRINTS = ('text', 'textarea', 'email', 'url', 'search')


class Message(str):
    """Stands in for a translation string. String methods return a plain
    ``str``, so processing it before translating loses the translation.
    """


def translate(msg):
    return 'a & b' if isinstance(msg, Message) else msg


def parse(markup):
    """Parse strictly and decode entities the same way a browser does."""
    return etree.fromstring(f'<root>{markup}</root>')


def text_of(element):
    return ''.join(element.itertext())


def render_translated(widget, request={}):
    data = widget.extract(request)
    data.translate_callable = translate
    return widget(data=data)


class TestTagAttributes(YafowilTestCase):
    def test_encodes_for_double_quotes(self):
        tag = Tag(lambda msg: msg)
        self.assertEqual(
            tag('i', title='a"b\'c<d>e&f'),
            '<i title="a&quot;b\'c&lt;d&gt;e&amp;f" />',
        )

    def test_encodes_data_attribute_for_single_quotes(self):
        tag = Tag(lambda msg: msg)
        self.assertEqual(
            tag('i', **{'data-x': 'a"b\'c<d>e&f'}),
            "<i data-x='a\"b&#x27;c&lt;d&gt;e&amp;f' />",
        )

    def test_data_attribute_keeps_json_readable(self):
        widget = factory(
            'text', name='w', value='', props={'data': {'items': ['a', "b'c"]}}
        )
        markup = widget()
        self.assertIn('data-items=\'["a", "b&#x27;c"]\'', markup)
        self.assertEqual(json.loads(parse(markup)[0].get('data-items')), ['a', "b'c"])

    def test_encodes_converted_values(self):
        tag = Tag(lambda msg: msg)
        self.assertEqual(
            tag('i', title=b'a&b', size=3),
            '<i size="3" title="a&amp;b" />',
        )

    def test_translates_before_encoding(self):
        self.assertEqual(
            Tag(translate)('i', title=Message('key')), '<i title="a &amp; b" />'
        )

    def test_leaves_inner_content_alone(self):
        tag = Tag(lambda msg: msg)
        self.assertEqual(
            tag('div', tag('b', 'x'), 'a&nbsp;b'), '<div><b>x</b>a&nbsp;b</div>'
        )


class TestTagEscape(YafowilTestCase):
    def test_escapes_text_content(self):
        tag = Tag(lambda msg: msg)
        for value, expected in (
            ('<b>a&b</b>', '&lt;b&gt;a&amp;b&lt;/b&gt;'),
            ('&amp;', '&amp;amp;'),
            ('a"b\'c', 'a"b\'c'),
            (b'a&b', 'a&amp;b'),
            (1, '1'),
            (1.5, '1.5'),
            (EMPTY_VALUE, ''),
            (UNSET, ''),
        ):
            with self.subTest(value=value):
                self.assertEqual(tag.escape(value), expected)

    def test_translates_before_escaping(self):
        self.assertEqual(Tag(translate).escape(Message('key')), 'a &amp; b')

    def test_message_of_translation_string_factory_stays_translatable(self):
        tag = Tag(lambda msg: getattr(msg, 'default', msg))
        self.assertEqual(tag.escape(_('key', default='a & b')), 'a &amp; b')


class TestValueRendering(YafowilTestCase):
    def test_input_value_round_trip(self):
        for blueprint in INPUT_BLUEPRINTS:
            for value in VALUES:
                with self.subTest(blueprint=blueprint, value=value):
                    widget = factory(blueprint, name='w', value=value)
                    self.assertEqual(parse(widget())[0].get('value'), value)

    def test_input_value_with_datatype_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory('text', name='w', value=value, props={'datatype': str})
                self.assertEqual(parse(widget())[0].get('value'), value)

    def test_input_value_from_request_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory('text', name='w')
                data = widget.extract({'w': value})
                self.assertEqual(parse(widget(data=data))[0].get('value'), value)

    def test_input_value_markup(self):
        widget = factory('text', name='w', value='<b>"x"&</b>')
        self.assertEqual(
            widget(),
            (
                '<input class="text" id="input-w" name="w" type="text" '
                'value="&lt;b&gt;&quot;x&quot;&amp;&lt;/b&gt;" />'
            ),
        )

    def test_input_value_is_translated(self):
        widget = factory('text', name='w', value=Message('key'))
        self.assertEqual(parse(render_translated(widget))[0].get('value'), 'a & b')

    def test_textarea_value_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory('textarea', name='w', value=value)
                self.assertEqual(parse(widget())[0].text, value)

    def test_textarea_value_from_request_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory('textarea', name='w')
                data = widget.extract({'w': value})
                self.assertEqual(parse(widget(data=data))[0].text, value)

    def test_textarea_value_markup(self):
        widget = factory('textarea', name='w', value='</b>&amp;', props={'wrap': None})
        self.assertIn('>&lt;/b&gt;&amp;amp;</textarea>', widget())

    def test_lines_value_round_trip(self):
        widget = factory('lines', name='w', value=list(VALUES))
        self.assertEqual(parse(widget())[0].text, '\n'.join(VALUES))

    def test_lines_display_round_trip(self):
        widget = factory('lines', name='w', value=list(VALUES), mode='display')
        self.assertEqual([li.text for li in parse(widget()).iter('li')], list(VALUES))

    def test_display_value_round_trip(self):
        for blueprint in DISPLAY_BLUEPRINTS:
            for value in VALUES:
                with self.subTest(blueprint=blueprint, value=value):
                    widget = factory(blueprint, name='w', value=value, mode='display')
                    self.assertEqual(parse(widget())[0].text, value)

    def test_display_value_only_is_escaped_in_template(self):
        widget = factory(
            'text',
            name='w',
            value='<b>x</b>',
            mode='display',
            props={'template': '<i>%s</i>'},
        )
        self.assertEqual(
            widget(),
            '<div class="display-text" id="display-w"><i>&lt;b&gt;x&lt;/b&gt;</i></div>',
        )

    def test_display_callable_template_stays_as_is(self):
        widget = factory(
            'text',
            name='w',
            value='ignored',
            mode='display',
            props={'template': lambda widget, data: '<i>a&nbsp;b</i>'},
        )
        self.assertEqual(
            widget(),
            '<div class="display-text" id="display-w"><i>a&nbsp;b</i></div>',
        )

    def test_display_number_keeps_numeric_template_working(self):
        for value, template, expected in (
            (3, '%d', '3'),
            (1.5, '%0.2f', '1.50'),
        ):
            with self.subTest(template=template):
                widget = factory(
                    'text',
                    name='w',
                    value=value,
                    mode='display',
                    props={'template': template},
                )
                self.assertEqual(parse(widget())[0].text, expected)

    def test_display_value_is_translated(self):
        widget = factory('text', name='w', value=Message('key'), mode='display')
        self.assertEqual(parse(render_translated(widget))[0].text, 'a & b')

    def test_display_proxy_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory(
                    'text',
                    name='w',
                    value=value,
                    mode='display',
                    props={'display_proxy': True},
                )
                display, proxy = parse(widget())
                self.assertEqual(display.text, value)
                self.assertEqual(proxy.get('value'), value)

    def test_value_types(self):
        for value, expected in (
            (b'a&b', 'a&b'),
            (1, '1'),
            (1.5, '1.5'),
            (EMPTY_VALUE, None),
        ):
            with self.subTest(value=value):
                textarea = factory('textarea', name='w', value=value)
                self.assertEqual(parse(textarea())[0].text, expected)
                display = factory('text', name='w', value=value, mode='display')
                self.assertEqual(parse(display())[0].text, expected)
                input_ = factory('text', name='w', value=value)
                self.assertEqual(parse(input_())[0].get('value'), expected or '')


class TestSelectRendering(YafowilTestCase):
    def test_block_round_trip(self):
        widget = factory(
            'select', name='w', props={'vocabulary': [(v, v) for v in VALUES]}
        )
        options = list(parse(widget()).iter('option'))
        self.assertEqual([option.get('value') for option in options], list(VALUES))
        self.assertEqual([option.text for option in options], list(VALUES))

    def test_block_term_is_translated(self):
        widget = factory(
            'select', name='w', props={'vocabulary': [('k', Message('key'))]}
        )
        option = next(parse(render_translated(widget)).iter('option'))
        self.assertEqual(option.text, 'a & b')

    def test_listing_round_trip(self):
        for multivalued in (False, True):
            with self.subTest(multivalued=multivalued):
                widget = factory(
                    'select',
                    name='w',
                    props={
                        'format': 'single',
                        'multivalued': multivalued,
                        'vocabulary': [(v, v) for v in VALUES],
                    },
                )
                root = parse(widget())
                self.assertEqual(
                    [text_of(label) for label in root.iter('label')], list(VALUES)
                )
                inputs = [
                    input_.get('value')
                    for input_ in root.iter('input')
                    if input_.get('type') != 'hidden'
                ]
                self.assertEqual(inputs, list(VALUES))

    def test_display_single_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                by_key = factory(
                    'select',
                    name='w',
                    value='k',
                    mode='display',
                    props={'vocabulary': [('k', value)]},
                )
                self.assertEqual(parse(by_key())[0].text, value)
                unknown_key = factory(
                    'select',
                    name='w',
                    value=value,
                    mode='display',
                    props={'vocabulary': [('k', 'K')]},
                )
                self.assertEqual(parse(unknown_key())[0].text, value)

    def test_display_multivalued_round_trip(self):
        widget = factory(
            'select',
            name='w',
            value=['k', *VALUES],
            mode='display',
            props={'multivalued': True, 'vocabulary': [('k', '<i>K</i>')]},
        )
        self.assertEqual(
            [li.text for li in parse(widget()).iter('li')],
            ['<i>K</i>', *VALUES],
        )


class TestCheckboxRendering(YafowilTestCase):
    def test_display_string_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory(
                    'checkbox',
                    name='w',
                    value=value,
                    mode='display',
                    props={'format': 'string'},
                )
                self.assertEqual(parse(widget())[0].text, value)

    def test_display_string_with_proxy_round_trip(self):
        widget = factory(
            'checkbox',
            name='w',
            value='<b>x</b>',
            mode='display',
            props={'format': 'string', 'display_proxy': True},
        )
        display = parse(widget())[0]
        self.assertEqual(display.text, '<b>x</b>')
        self.assertEqual(display.find('input').get('value'), '<b>x</b>')


class TestFileRendering(YafowilTestCase):
    def test_display_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory(
                    'file',
                    name='w',
                    value={
                        'file': io.BytesIO(b'x'),
                        'filename': value,
                        'mimetype': value,
                    },
                    mode='display',
                )
                filename, mimetype, _size = parse(widget()).iter('li')
                self.assertEqual(filename.find('strong').tail, value)
                self.assertEqual(mimetype.find('strong').tail, value)

    def test_display_keeps_default_message_translatable(self):
        widget = factory(
            'file', name='w', value={'file': io.BytesIO(b'x')}, mode='display'
        )
        data = widget.extract({})
        data.translate_callable = lambda msg: getattr(msg, 'default', msg)
        filename = next(parse(widget(data=data)).iter('li'))
        self.assertEqual(filename.find('strong').tail, 'Unknown')

    def test_options_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = factory(
                    'file',
                    name='w',
                    value={'file': io.BytesIO(b'x')},
                    props={'vocabulary': [('keep', value)]},
                )
                self.assertEqual(next(parse(widget()).iter('span')).text, value)


class TestErrorRendering(YafowilTestCase):
    def widget(self, msg, props={}):
        def extractor(widget, data):
            raise ExtractionError(msg)

        return factory(
            'error:*invalid:text',
            name='w',
            props=props,
            custom={'invalid': {'extractors': [extractor]}},
        )

    def test_message_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = self.widget(value)
                data = widget.extract({'w': ''})
                message = next(parse(widget(data=data)).iter('div')).find('div')
                self.assertEqual(message.get('class'), 'errormessage')
                self.assertEqual(message.text, value)

    def test_message_without_message_tag_round_trip(self):
        for value in VALUES:
            with self.subTest(value=value):
                widget = self.widget(value, props={'error.message_tag': None})
                data = widget.extract({'w': ''})
                self.assertEqual(parse(widget(data=data))[0].text, value)

    def test_message_is_translated(self):
        for props in ({}, {'error.message_tag': None}):
            with self.subTest(props=props):
                widget = self.widget(Message('key'), props=props)
                root = parse(render_translated(widget, {'w': ''}))
                self.assertEqual(text_of(root[0]), 'a & b')


class TestDeveloperContent(YafowilTestCase):
    """These props might contain markup on purpose and are never filled with
    user data, see the widget documentation.
    """

    def test_label_stays_as_is(self):
        widget = factory('label:text', name='w', value='', props={'label': '<i>x</i>'})
        self.assertIn('<i>x</i>', widget())

    def test_help_stays_as_is(self):
        widget = factory('help:text', name='w', value='', props={'help': '<i>x</i>'})
        self.assertIn('<i>x</i>', widget())

    def test_tag_text_stays_as_is(self):
        widget = factory('tag', name='w', props={'tag': 'p', 'text': '<i>x</i>'})
        self.assertIn('<i>x</i>', widget())
