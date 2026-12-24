# Accessibility

Loghi-studio is built to be fully usable with a keyboard and a screen reader, and with enlarged text.

- **Text**: large, and larger or smaller with the buttons A− and A+.
- **Contrast**: one dark theme. Text has a contrast of at least 7:1 with its background, and of 12:1 or higher with the button
  High contrast.
- **Keyboard**: everything works without a mouse, with a visible focus ring.
- **Screen reader**: every field and button has a label; messages come in a status line (`aria-live`).
- **Colour**: meaning is never carried by colour alone. There is always a word or a symbol too.
- **Dark Reader**: this browser extension is switched off for the page (`darkreader-lock`), because it lowers the contrast.

## Keys for the tabs
| Key | Does |
|---|---|
| Left and right arrow | the tab before, the next tab |
| Home and End | the first tab, the last tab |

## Keys in the tab View
| Key | Does |
|---|---|
| Left and right arrow | previous and next scan |
| Up and down arrow | previous and next line; the scan zooms to that line |
| + and − | zoom in and out |
| 0 | the whole scan |
| W | full width |
| L | line boxes on or off |
| C | show how sure Loghi is, on or off |
| E | correct the chosen line, or the first line of the scan that was not checked yet |
| S | select a piece of the scan |
| Shift + up or down arrow | make the piece larger or smaller, from the chosen line |
| Esc | all lines again, or let go of the line |

## Keys in the tab Correct
| Key | Does |
|---|---|
| Enter | save and go to the next line |
| Alt + W | save; only some words were corrected |
| Alt + U | the line is unreadable |
| Alt + N | next line, without saving |
| Alt + P | the line before |
| Alt + Z | withdraw the last save |
| Alt + O | use the text of the other reader, when there is one |
| Alt + V | use the proposal, when there is one |

## Not done yet
- No full round with a screen reader by an outside tester has been done yet.
- The login page of server mode has no button for high contrast.

Did you meet a barrier? Please tell us with a
[bug report](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=1-bug-report.yml), and tick the box about
accessibility. Which screen reader and browser you use helps a lot.
