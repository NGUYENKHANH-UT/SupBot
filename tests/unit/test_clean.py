from models import Article
from stages.clean import clean_article

FP = "v1-c800o400-strip"
BASE = "https://support.optisigns.com/hc/en-us/articles/1-x"


def make(body, updated_at="2026-01-01T00:00:00Z"):
    return Article(
        slug="1-x",
        title="Sample",
        html_url=BASE,
        updated_at=updated_at,
        body_html=body,
    )


def test_keeps_headings():
    doc = clean_article(make("<h2>Step 1</h2><p>Do this.</p>"), FP, "strip")
    assert "## Step 1" in doc.markdown
    assert "Do this." in doc.markdown


def test_keeps_code_block():
    doc = clean_article(make("<pre><code>print('hi')</code></pre>"), FP, "strip")
    assert "print('hi')" in doc.markdown
    assert "```" in doc.markdown


def test_relative_links_become_absolute():
    doc = clean_article(make('<a href="/hc/en-us/articles/2">next</a>'), FP, "strip")
    assert "(https://support.optisigns.com/hc/en-us/articles/2)" in doc.markdown


def test_drops_base64_and_mceclip_images():
    body = (
        '<img src="data:image/png;base64,AAAA" alt="Logo here">'
        '<img src="https://x/mceclip0.png" alt="Pasted image">'
    )
    doc = clean_article(make(body), FP, "strip")
    assert "base64" not in doc.markdown
    assert "mceclip" not in doc.markdown


def test_drops_small_icons():
    body = '<img src="https://x/icon.png" alt="Helpful icon" width="16" height="16">'
    doc = clean_article(make(body), FP, "strip")
    assert "Helpful icon" not in doc.markdown


def test_meaningful_alt_kept_as_placeholder():
    doc = clean_article(
        make('<img src="https://x/a.png" alt="Add Screen button" width="624">'),
        FP, "strip",
    )
    assert "[Image: Add Screen button]" in doc.markdown


def test_filename_alt_is_dropped():
    doc = clean_article(make('<img src="https://x/a.png" alt="screenshot.png">'), FP, "strip")
    assert "screenshot.png" not in doc.markdown
    assert "[Image]" in doc.markdown


def test_youtube_iframe_becomes_link():
    body = '<iframe src="https://www.youtube.com/embed/abc"></iframe>'
    doc = clean_article(make(body), FP, "strip")
    assert "[Video: Sample](https://www.youtube.com/embed/abc)" in doc.markdown
    assert "<iframe" not in doc.markdown


def test_other_iframes_are_removed():
    body = '<iframe src="https://ads.example.com/x"></iframe><p>kept</p>'
    doc = clean_article(make(body), FP, "strip")
    assert "ads.example.com" not in doc.markdown
    assert "kept" in doc.markdown


def test_script_is_removed():
    doc = clean_article(make("<script>alert(1)</script><p>ok</p>"), FP, "strip")
    assert "alert" not in doc.markdown
    assert "ok" in doc.markdown


def test_note_callout_becomes_blockquote():
    body = (
        '<figure class="wysiwyg-table"><table><tbody>'
        "<tr><td><p><strong>NOTE</strong></p></td></tr>"
        "<tr><td>Files in Trash still count toward storage.</td></tr>"
        "</tbody></table></figure>"
    )
    doc = clean_article(make(body), FP, "strip")
    assert "> Note: Files in Trash still count toward storage." in doc.markdown


def test_empty_anchor_is_removed():
    doc = clean_article(make('<a name="WhatYoullNeed"></a><p>Text</p>'), FP, "strip")
    assert "WhatYoullNeed" not in doc.markdown


def test_frontmatter_has_article_url():
    doc = clean_article(make("<p>x</p>"), FP, "strip")
    assert doc.markdown.startswith("---\n")
    assert f"Article URL: {BASE}" in doc.markdown


def test_hash_depends_on_fingerprint_not_updated_at():
    body = "<p>same content</p>"
    a = clean_article(make(body, "2026-01-01T00:00:00Z"), FP, "strip")
    b = clean_article(make(body, "2026-06-01T00:00:00Z"), FP, "strip")
    c = clean_article(make(body), "v1-c1200o600-strip", "strip")
    assert a.content_hash == b.content_hash
    assert a.content_hash != c.content_hash
    
    
def test_related_articles_section_removed():
    body = (
        "<p>Keep this.</p>"
        "<h2>Related Articles</h2>"
        '<ul><li><a href="https://x/other?ref=related">Other</a></li></ul>'
    )
    doc = clean_article(make(body), FP, "strip")
    assert "Keep this." in doc.markdown
    assert "Related Articles" not in doc.markdown
    assert "Other" not in doc.markdown


def test_ref_parameter_stripped_from_links():
    doc = clean_article(make('<a href="/hc/en-us/articles/2?ref=related">x</a>'), FP, "strip")
    assert "ref=related" not in doc.markdown
    assert "(https://support.optisigns.com/hc/en-us/articles/2)" in doc.markdown


def test_in_page_toc_with_relative_anchors_removed_but_normal_list_kept():
    body = (
        '<ul><li><a href="#Intro">Intro</a></li></ul>'
        '<h2 id="Intro">Intro</h2>'
        '<ul><li><a href="https://x/a">Link A</a></li></ul>'
    )
    doc = clean_article(make(body), FP, "strip")
    assert "](#Intro)" not in doc.markdown
    assert "Link A" in doc.markdown


def test_toc_with_absolute_anchor_links_removed():
    body = (
        f'<ul><li><a href="{BASE}#Intro">Intro</a></li></ul>'
        '<h2 id="Intro">Intro</h2><p>Body text.</p>'
    )
    doc = clean_article(make(body), FP, "strip")
    assert f"]({BASE}#Intro)" not in doc.markdown
    assert "## Intro" in doc.markdown
    assert "Body text." in doc.markdown


def test_same_page_anchor_unwrapped_to_text():
    body = f'<p>Skip to <a href="{BASE}#Step3">step 3</a> below.</p>'
    doc = clean_article(make(body), FP, "strip")
    assert "Skip to step 3 below." in doc.markdown
    assert "#Step3" not in doc.markdown


def test_external_link_with_fragment_kept():
    body = '<p><a href="https://other.example/page#x">other</a></p>'
    doc = clean_article(make(body), FP, "strip")
    assert "(https://other.example/page#x)" in doc.markdown
    

def test_content_list_with_same_page_link_is_kept():
    body = (
        "<p>Fill in:</p><ul>"
        f'<li><strong>Client ID -</strong> The ID from <a href="{BASE}#Step1">the last step</a></li>'
        "<li><strong>Name -</strong> Any name</li>"
        "</ul>"
    )
    doc = clean_article(make(body), FP, "strip")
    assert "Client ID" in doc.markdown
    assert "Name" in doc.markdown
    
    
def test_marketing_links_unwrapped_to_text():
    body = (
        '<p>Requires <a href="https://www.optisigns.com/pricing">Pro Plus</a> plan.</p>'
        '<p>See <a href="https://optisigns.com/blog/x">our blog</a>.</p>'
    )
    doc = clean_article(make(body), FP, "strip")
    assert "Requires Pro Plus plan." in doc.markdown
    assert "See our blog." in doc.markdown
    assert "optisigns.com/pricing" not in doc.markdown
    assert "optisigns.com/blog" not in doc.markdown


def test_support_links_kept():
    body = '<p><a href="https://support.optisigns.com/hc/en-us/articles/1">Guide</a></p>'
    doc = clean_article(make(body), FP, "strip")
    assert "(https://support.optisigns.com/hc/en-us/articles/1)" in doc.markdown


def test_third_party_and_mailto_links_kept():
    body = (
        '<p><a href="https://help.tableau.com/x">Tableau docs</a></p>'
        '<p><a href="mailto:support@optisigns.com">email us</a></p>'
    )
    doc = clean_article(make(body), FP, "strip")
    assert "(https://help.tableau.com/x)" in doc.markdown
    assert "mailto:support@optisigns.com" in doc.markdown
    
    
def test_empty_attachment_link_is_removed():
    body = '<p>Hello</p><a href="https://support.optisigns.com/hc/article_attachments/1"></a>'
    doc = clean_article(make(body), FP, "strip")
    assert "article_attachments" not in doc.markdown
    assert "Hello" in doc.markdown


def test_linked_image_with_alt_keeps_its_text():
    body = '<a href="https://x/y"><img src="https://x/a.png" alt="Add Screen button" width="624"></a>'
    doc = clean_article(make(body), FP, "strip")
    assert "[Image: Add Screen button]" in doc.markdown


def test_space_inside_strong_moves_outside():
    doc = clean_article(make("<p>An OptiSigns<strong> Standard Plan or higher</strong> account</p>"), FP, "strip")
    assert "An OptiSigns **Standard Plan or higher** account" in doc.markdown


def test_space_before_period_removed_after_strong():
    doc = clean_article(make("<p>Click <strong>Regenerate </strong>.</p>"), FP, "strip")
    assert "Click **Regenerate**." in doc.markdown


def test_underscores_are_not_escaped():
    doc = clean_article(make("<p>Set grant_type to client_credentials</p>"), FP, "strip")
    assert "grant_type" in doc.markdown
    assert "grant\\_type" not in doc.markdown