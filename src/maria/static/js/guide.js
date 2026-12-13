// "How to use Maria": every task as small, plain steps, with a button that takes you to the right place.
// Opened from the ? button at the top, F1, the command palette, /guide, the welcome screen and Workshop → System.

import { h, iconEl, sheet, activeSheet, button } from './ui.js';
import { renderMarkdown } from './markdown.js';
import { emit } from './state.js';
import { newConversation } from './chat.js';

const INSTALL_WINDOWS = 'irm https://raw.githubusercontent.com/KernelErlang/Maria/main/install.ps1 | iex';
const INSTALL_UNIX = 'curl -fsSL https://raw.githubusercontent.com/KernelErlang/Maria/main/install.sh | sh';

// Each part: a title, an optional line of explanation, numbered steps, an optional tip, and buttons that go there.
const go = (name, tab) => () => emit('open-panel', { name, tab });
const leave = (fn) => () => { activeSheet()?.close(); fn(); };

export const GUIDE = [
  {
    id: 'start', label: 'Start here',
    lead: 'New to Maria? Read this page first. It takes two minutes.',
    parts: [
      {
        title: 'What Maria is',
        text: 'Maria is a helper you talk to by typing, like sending messages to a friend. To think, she uses an AI **model** (she calls it a *vessel*). She runs on **your own computer**. She can remember what you tell her, read the folders of notes you allow, search the web, and do tasks for you.',
      },
      {
        title: 'Open Maria',
        steps: [
          '**On Windows:** double-click **Maria** on your desktop, or click the **Start** button and then **Maria**.',
          '**On a Mac:** open **Launchpad** (or press ⌘ Space and type *Maria*) and click **Maria**.',
          '**On Linux:** open your applications menu and click **Maria**.',
          'Her window opens. If she is already open, this simply shows her window again.',
        ],
        tip: 'You can also type `maria` in a terminal and press Enter.',
      },
      {
        title: 'Your first visit',
        text: 'The first time, a short welcome guide asks a few questions. Nothing you choose is final: everything can be changed later.',
        steps: [
          'Type your name, then click **Onward**.',
          'Choose a model if one is listed (if none is, that is fine: see the page **Give her a brain**). Click **Onward**.',
          'Choose how private your conversations are. If unsure, keep **Ask me first**. Click **Onward**.',
          'Choose how she speaks. If unsure, keep what is chosen. Click **Onward**.',
          'If you keep notes on your computer, type the folder\'s address, and choose **Read only** (she can only read) or **Read & write** (she may also change notes, but only after you say yes). You can leave it empty. Click **Onward**.',
          'Pick a look you like, then click **Begin**.',
        ],
        tip: 'In a hurry? Click **Skip the guide**. You can run it again from Workshop → System.',
        actions: [{ label: 'Run the welcome guide again', icon: 'sigil', run: leave(() => emit('onboarding')) }],
      },
      {
        title: 'What is on the screen',
        steps: [
          '**On the left:** your conversations. Click one to open it. The **New conversation** button starts a fresh one. The search box finds old ones.',
          '**At the bottom left:** her rooms. **Journal** (what she remembers), **Archive** (your notes), **Covenants** (extra tools), **Rituals** (tasks on a schedule) and **Workshop** (all settings).',
          '**At the top:** the name of the conversation, the **model button** (which model answers), the **veil button** (how private this conversation is), and **⋯** (more actions for this conversation).',
          '**At the bottom:** the big box where you type, and the buttons under it.',
          '**The ? button at the top right**, or the **F1** key, opens this guide at any time.',
        ],
      },
      {
        title: 'Close Maria',
        steps: [
          'If she opened in her own window, just close the window.',
          'If she opened in your web browser: press **Ctrl K** (on a Mac **⌘ K**), type **rest**, press **Enter**, then click **Let her rest**. You may then close the browser tab.',
        ],
        actions: [{ label: 'Let her rest now', icon: 'moon', run: leave(() => emit('rest')) }],
      },
    ],
  },
  {
    id: 'models', label: 'Give her a brain',
    lead: 'Maria needs a model to think. Until she has one, she can only echo you. Choose **one** of the two ways below. Both are free.',
    parts: [
      {
        title: 'Way 1: free and private, on your own computer (Ollama)',
        text: 'Best for privacy: nothing leaves your computer. You need about 3 GB of free space. A recent computer works best.',
        steps: [
          'Open your web browser and go to **ollama.com**.',
          'Click **Download**, then install it like any other program (double-click the file you downloaded, then click **Next** until it is done).',
          '**Windows:** press the **Windows key**, type **PowerShell**, press **Enter**. **Mac:** press **⌘ Space**, type **Terminal**, press **Enter**.',
          'In the window that opens, type `ollama pull llama3.2` and press **Enter**. Wait until it says **success** (a few minutes).',
          'Come back to Maria. Click **Workshop** at the bottom left.',
          'Click the **Vessels** tab at the top, if it is not already open.',
          'Click **Seek local vessels**. After a moment she finds Ollama and its model.',
          'In **Default vessel**, choose **llama3.2**. That is all: she now thinks with it.',
        ],
        actions: [{ label: 'Open Workshop → Vessels', icon: 'chip', run: go('workshop', 'vessels') }],
      },
      {
        title: 'Way 2: free, in the cloud (OpenRouter)',
        text: 'Works on any computer, even a slow one. Your messages travel to that company to be answered, and Maria asks your permission first.',
        steps: [
          'In your web browser, go to **openrouter.ai** and click **Sign up** (it is free).',
          'Once signed in, open the **Keys** page and click **Create key**. Copy the long key it shows you.',
          'Come back to Maria. Click **Workshop**, then the **Vessels** tab.',
          'Scroll down to the **OpenRouter** box and click **Set key**.',
          'Paste the key (Ctrl V, or ⌘ V on a Mac) and click **Keep it**.',
          'Under the OpenRouter box, its models appear in a list you can scroll. Type in the box above them to find one (for example **qwen**), then click a model whose name ends with **:free**: it becomes her default.',
        ],
        tip: 'Google, Groq and others give free keys too. They are all listed in Workshop → Vessels, each with a link to get a key.',
        actions: [{ label: 'Open Workshop → Vessels', icon: 'chip', run: go('workshop', 'vessels') }],
      },
      {
        title: 'Use a different model for one conversation',
        steps: [
          'Click the **model button** at the top of the screen (it shows the current model\'s name).',
          'Type a few letters to find a model (the list can be long), or scroll, then click the one you want. Only this conversation changes.',
          'To close the list without choosing, click anywhere outside it or press **Esc**.',
        ],
      },
    ],
  },
  {
    id: 'talk', label: 'Talk to her',
    lead: 'Talking to Maria is like sending messages.',
    parts: [
      {
        title: 'Send a message',
        steps: [
          'Click the big box at the bottom that says *Speak, and she listens…*',
          'Type what you want to say or ask.',
          'Press **Enter** (or click the round button on the right). To start a new line instead, press **Shift + Enter**.',
          'Her answer appears word by word. Wait until it finishes.',
        ],
        actions: [{ label: 'Start a new conversation', icon: 'plus', run: leave(() => newConversation()) }],
      },
      {
        title: 'Stop her in the middle of an answer',
        steps: ['Press the **Esc** key, or click the red square button at the bottom right.'],
      },
      {
        title: 'Start a new conversation, or go back to an old one',
        steps: [
          'Click **New conversation** at the top left to start fresh.',
          'Every conversation stays in the list on the left. Click one to open it again.',
          'To find an old one, type a word from it in the search box at the top left.',
        ],
      },
      {
        title: 'Do something with an answer',
        text: 'Move your mouse over an answer (on a phone, tap it). Small buttons appear under it:',
        steps: [
          '**Copy**: copies the answer, to paste anywhere.',
          '**Read aloud**: she reads it to you.',
          '**Answer again**: she writes a new answer. Arrows let you flip between the old and new ones.',
          '**Duel**: another model answers the same question, to compare.',
          '**Inscribe in her journal**: she remembers it for good.',
          '**Pin**: she always keeps this answer in mind in this conversation.',
          '**Correct this answer**: you fix it yourself.',
          '**Delete**: removes it (and everything after it).',
        ],
      },
      {
        title: 'Change what you asked',
        steps: ['Move your mouse over your own message.', 'Click the pencil, **Edit and ask again**.', 'Change the words and press **Enter**. Your first version is kept, and arrows let you flip back to it.'],
      },
      {
        title: 'Give her a file to read',
        steps: [
          'Click the **paperclip** at the bottom left of the typing box. (Or drag a file into the window, or paste it.)',
          'Choose the file: PDF, Word, text, code or a picture.',
          'Type what you want to know about it, and press **Enter**.',
        ],
        tip: 'To look at pictures, she needs a model that can see. If yours cannot, she will tell you.',
      },
      {
        title: 'Speak instead of typing',
        steps: ['Click the **microphone** next to the send button.', 'Speak. Your words appear in the box.', 'Click the microphone again to stop, then press **Enter**.'],
        tip: 'Your browser may ask permission to use the microphone the first time: click **Allow**.',
      },
      {
        title: 'A secret conversation (a dream)',
        steps: [
          'Click the **moon** button next to **New conversation**.',
          'Talk as usual. In a dream she remembers nothing, and the conversation is never saved.',
        ],
      },
    ],
  },
  {
    id: 'notes', label: 'Your notes and folders',
    lead: 'Maria can read folders of notes on your computer, but **only the folders you allow**, and each one in the way you choose.',
    parts: [
      {
        title: 'The two kinds of permission',
        steps: [
          '**Read only:** she can find, read and quote your notes. She can **never** change them. (This is the safe choice, and the usual one.)',
          '**Read & write:** she can also offer to change or add notes. She shows you the exact change first, and **nothing is changed until you click Seal it**.',
          'She cannot see any other folder on your computer, and she never reads hidden or secret files (like passwords or keys).',
        ],
      },
      {
        title: 'Let her read a folder',
        steps: [
          'Find the folder\'s address. **Windows:** open the folder, click the bar at the top that shows its name, and press **Ctrl C** to copy. **Mac:** right-click the folder while holding the **Option** key, and choose **Copy … as Pathname**.',
          'In Maria, click **Archive** at the bottom left.',
          'Click the **Folders & index** tab at the top.',
          'Click in the **Folder** box and paste the address (Ctrl V, or ⌘ V on a Mac).',
          'Leave **Access** on **Read only**, unless you want her to be able to change notes.',
          'Click **Grant**. The folder now appears in the list.',
        ],
        tip: 'Only .md, .markdown and .txt files are notes. An Obsidian vault works perfectly.',
        actions: [{ label: 'Open Archive → Folders', icon: 'archive', run: go('archive', 'connect') }],
      },
      {
        title: 'Change a folder\'s permission, or take it back',
        steps: [
          'Click **Archive**, then **Folders & index**.',
          'Next to the folder, click **Read only** or **Read & write**. It changes at once.',
          'To take the folder back completely, click **Revoke**, then **Revoke** again. Your notes themselves are not touched.',
        ],
      },
      {
        title: 'Ask a question about your notes',
        steps: [
          'Under the typing box, click **Notes**.',
          'Type your question, for example *When is my dentist appointment?*, and press **Enter**.',
          'She answers with **exact quotes** from your notes, and shows which note and which line each one comes from.',
          'Click **Notes** again when you want to talk normally.',
        ],
        tip: 'If your notes do not contain the answer, she says so plainly instead of guessing.',
      },
      {
        title: 'When she wants to change a note',
        steps: [
          'A card appears showing exactly what would change: added lines in green, removed lines in red.',
          'Read it.',
          'Click **Seal it** to allow the change, or **Forbid** to refuse. If you refuse, nothing changes at all.',
        ],
        tip: 'Before any change, she keeps a copy of the old note in a safe place, just in case.',
      },
      {
        title: 'Read your notes yourself',
        steps: [
          'Click **Archive**, then the **Notes** tab.',
          'Click a folder to open it, then click a note to read it.',
          'Notes in a **Read & write** folder have an **Edit** button. Notes in a **Read only** folder show a lock and **Read only** instead.',
        ],
        actions: [{ label: 'Open the Archive', icon: 'archive', run: go('archive', 'notes') }],
      },
    ],
  },
  {
    id: 'modes', label: 'Ways to answer',
    lead: 'Under the typing box are four buttons. They change **how** she answers your next message. Click one to turn it on, and click it again to turn it off.',
    parts: [
      {
        title: 'The four buttons',
        steps: [
          '**No tools:** she just talks, from what she knows. Fast and simple.',
          '**Notes:** she answers from your notes, with exact quotes (see *Your notes and folders*).',
          '**Web:** she searches the internet first, and tells you which pages she used. For prices and other things that change, she reads the page itself and tells you where each number came from. If she could not confirm one, she says so: check the store before you buy.',
          '**Divide:** for a big job with many parts. She splits it into small tasks, sends the hardest ones to your strongest model first and the easy ones to lighter models, then puts everything together.',
        ],
      },
      {
        title: 'Set up Divide in one click',
        steps: [
          'Click **Workshop**, then the **Vessels** tab.',
          'Scroll to **Dividing the hunt**.',
          'Click **Suggest tiers from my vessels**.',
          'Check her suggestion, then click **Arrange them**.',
        ],
        actions: [{ label: 'Open Workshop → Vessels', icon: 'divide', run: go('workshop', 'vessels') }],
      },
      {
        title: 'Shortcuts you can type',
        steps: [
          'Type **/** (a slash) in the typing box. A list of commands appears.',
          'Click one, or keep typing its name and press **Enter**. For example **/new** starts a new conversation, **/dream** a secret one, **/notes** plus a question asks your notes.',
        ],
      },
    ],
  },
  {
    id: 'memory', label: 'Her memory',
    lead: 'Maria remembers important things about you between conversations, like a friend would. You can always see, change or delete what she remembers.',
    parts: [
      {
        title: 'Tell her something to remember',
        steps: ['In the typing box, write for example: *Remember that I am allergic to peanuts.*', 'Press **Enter**. She confirms that she wrote it down.'],
      },
      {
        title: 'See what she remembers',
        steps: [
          'Click **Journal** at the bottom left.',
          'The **Memories** tab lists everything she keeps, grouped by kind.',
          'Next to each memory you can change it, pin it (she always keeps it in mind), put it away, or delete it.',
        ],
        actions: [{ label: 'Open her Journal', icon: 'journal', run: go('journal') }],
      },
      {
        title: 'If she asks before remembering',
        steps: [
          'Click **Journal**, then the **Awaiting blessing** tab.',
          'Click **Bless** to keep a memory, or delete the ones you do not want.',
        ],
        tip: 'Whether she asks first is set in Workshop → Memory → Autonomy.',
      },
      {
        title: 'Make her forget',
        steps: ['Click **Journal**, find the memory, and delete it.', 'Or type in the box: *Forget that …* and press **Enter**.', 'To stop her remembering anything at all: **Workshop** → **Memory** → turn off **Remember at all**.'],
      },
    ],
  },
  {
    id: 'privacy', label: 'Privacy and safety',
    lead: 'Everything Maria keeps stays on your computer. These are the controls that decide what may leave it.',
    parts: [
      {
        title: 'The veil: how private one conversation is',
        text: 'The **veil button** is at the top of the screen. Click it to choose:',
        steps: [
          '**Unveiled:** any model you choose may read this conversation.',
          '**Ask** (the usual choice): before a model on the internet reads the conversation, she shows a card. Click **For this conversation** to allow it, or **Keep it here** to refuse.',
          '**Veiled:** the conversation never leaves your computer. Only models on your computer answer, and she does not use the internet.',
        ],
      },
      {
        title: 'What she is allowed to touch',
        steps: [
          'Only the folders you granted in **Archive → Folders & index**, and only in the way you chose (read only, or read & write).',
          'She never changes a note without your **Seal it**.',
          'Extra tools (covenants) ask before each use: **Allow once**, **Always allow this tool**, or **Refuse**.',
        ],
      },
      {
        title: 'Her own files are kept private',
        steps: [
          'Every time she starts, she checks that only you can open her files (her settings, keys and memories).',
          'If she ever warns that others could open them, open a terminal and type `maria doctor --repair`, then press **Enter**. That fixes it.',
        ],
      },
      {
        title: 'Keep a backup',
        steps: ['Click **Workshop**, then the **System** tab.', 'Click **Download a backup**. Keep the file somewhere safe.'],
        actions: [{ label: 'Open Workshop → System', icon: 'download', run: go('workshop', 'system') }],
      },
    ],
  },
  {
    id: 'more', label: 'More she can do',
    lead: 'Once you are comfortable, these make her even more useful.',
    parts: [
      {
        title: 'Find anything quickly',
        steps: ['Press **Ctrl K** (on a Mac **⌘ K**).', 'Type what you want, for example *theme* or *journal*.', 'Press **Enter**.'],
        actions: [{ label: 'Open the command palette', icon: 'search', run: leave(() => emit('palette')) }],
      },
      {
        title: 'Save a message you send often (incantations)',
        steps: ['Click the **scroll** button next to the four mode buttons.', 'Click an incantation to use it, or save a new one.', 'Next time, it is one click away.'],
      },
      {
        title: 'Let her do something on a schedule (rituals)',
        steps: [
          'Click **Rituals** at the bottom left.',
          'Click **Appoint a ritual**.',
          'Write what she should do, for example *Every morning, tell me the date and what my notes say I planned today.*',
          'Choose when, then click **Appoint**. Each time, her answer appears as a conversation.',
        ],
        actions: [{ label: 'Open Rituals', icon: 'ritual', run: go('rituals') }],
      },
      {
        title: 'Give her extra tools (covenants)',
        steps: [
          'Click **Covenants** at the bottom left, then the **Catalog** tab.',
          'Find a tool you want and click **Bind**.',
          'Fill in what it asks for (if anything), then click **Bind** again.',
        ],
        tip: 'Some tools need a free helper program (Node.js or uv). Maria tells you which one if it is missing.',
      },
      {
        title: 'Make a presentation (PowerPoint)',
        steps: [
          'Type what you want, for example: *Make a presentation about the history of lighthouses*. Or attach a PDF or Word file with the **paperclip** and type: *Turn this into a presentation.*',
          'Press **Enter**. She searches the web and reads the best pages first, so this can take a few minutes.',
          'When she is done, a card with the file name appears under her answer. Click **Download**.',
          'Open the file with PowerPoint (or Google Slides, Keynote or LibreOffice). Speaker notes are under each slide.',
          'Want changes? Just say so, for example: *Use the ivory theme, and add a slide about the keepers.* She makes a new version.',
          'To keep a copy in one of your folders, say: *Save it to Maria_notes/Decks*. The folder must be **Read & write**, and you click **Seal it** to allow it.',
        ],
        tip: 'Pictures come free from Wikimedia Commons, with their authors credited on the last slide. For long decks, give your model a context length of 32,000 or more in LM Studio.',
      },
      {
        title: 'Let her choose pictures by looking at them',
        steps: [
          'In LM Studio, download a model that can see (its card shows an eye), for example **Qwen2.5-VL 7B** or **Gemma 3 12B**, and load it.',
          'In Maria, click **Workshop**, then **Vessels**, and click **Seek local vessels**.',
          'Click the **Tools** tab. In **Vessel that judges pictures**, choose that model.',
          'That is all. When she makes a presentation or a document, she now looks at a few pictures for each place and picks the best one, or none if they are poor.',
        ],
        tip: 'If your main model can already see, she uses it by herself, and you can skip choosing one.',
      },
      {
        title: 'Write a Word document',
        steps: [
          'Type for example: *Write a two-page report on solar panels for my home, as a Word document.* Or attach a file and say *Turn this into a report.*',
          'Press **Enter** and wait while she researches and writes.',
          'Click **Download** on the card under her answer, and open the file in Word (or Google Docs or LibreOffice).',
        ],
      },
      {
        title: 'Make a spreadsheet',
        steps: [
          'Type for example: *Make a spreadsheet of my monthly budget: rent 1200, food 300, travel 150, with a total and a chart.*',
          'Press **Enter**. Click **Download** on the card, and open it in Excel.',
        ],
        tip: 'Totals and simple formulas work. For your safety, she never writes formulas that could reach the internet or run programs.',
      },
      {
        title: 'Take a quiz',
        steps: [
          'Type for example: *Quiz me on the French Revolution, ten questions.* Or attach your study notes and say *Make a quiz from this.*',
          'The quiz appears under her answer. Tick your answers.',
          'Click **Check my answers**. Right answers turn green, wrong ones red, and each question shows why.',
          'Click **Try again** to start over, or **Download the quiz page** to keep it or send it to someone.',
        ],
      },
      {
        title: 'Write an email (she never sends it)',
        steps: [
          'Type for example: *Write an email to ada@example.org thanking her for the meeting, and attach the presentation.*',
          'Read the draft on the card under her answer.',
          'Click **Open in my mail app**: your mail program opens with the email filled in. Check it, and press **Send** there yourself.',
          'If you asked for an attachment, click **Download the draft** instead and open that file: it carries the attachment.',
        ],
        tip: 'Maria cannot send email and has no access to your mail account. Nothing leaves until you press Send yourself.',
      },
      {
        title: 'Put something in your calendar',
        steps: [
          'Type for example: *Put my dentist appointment on Friday at 3pm in my calendar, with a reminder an hour before.*',
          'Check the day and time shown on the card.',
          'Click **Add to calendar**, then open the downloaded file: Outlook or Apple Calendar asks to add it. In Google Calendar, use Settings → Import.',
        ],
      },
      {
        title: 'Use Maria on your phone',
        text: 'At home, on the same Wi-Fi as this computer. Maria keeps running on the computer; the phone only shows her.',
        steps: [
          'Click **Workshop**, then the **System** tab.',
          'Under **Your phone**, turn on **Let my phone use Maria**. A square code appears.',
          'Connect your phone to the same Wi-Fi. Open its **camera**, point it at the code, and tap the link that appears.',
          'Maria opens in the phone\'s browser. To keep her a tap away, choose **Add to Home screen** in the browser\'s menu.',
          'The first time, Windows may ask whether Python may use the network: choose **private networks** only.',
        ],
        tip: 'Anyone with the link can use Maria. If it reached someone else, click **Forge a new link**: every other device is signed out. Turn the switch off when you no longer need it.',
        actions: [{ label: 'Open Workshop → System', icon: 'sliders', run: go('workshop', 'system') }],
      },
      {
        title: 'Change her look and her manner',
        steps: [
          '**Look:** Workshop → **Appearance**. Pick a theme, the text size and the effects.',
          '**Manner:** Workshop → **Manner & voice**. Choose how she speaks, how long her answers are, and her voice when reading aloud.',
        ],
        actions: [{ label: 'Open Workshop → Appearance', icon: 'palette', run: go('workshop', 'appearance') }],
      },
    ],
  },
  {
    id: 'help', label: 'If something goes wrong',
    lead: 'Most problems have a simple fix. Find yours below.',
    parts: [
      {
        title: '"No vessel is ready"',
        steps: ['She has no model yet. Follow the page **Give her a brain**.'],
      },
      {
        title: '"She does not recognise you", or a locked page',
        steps: ['Close this browser tab.', 'Open Maria again from her shortcut (or type `maria` in a terminal).'],
      },
      {
        title: '"The connection to the maria server is lost"',
        steps: ['She has stopped. Open her again from her shortcut, and the page reconnects by itself.'],
      },
      {
        title: 'An answer is wrong or poor',
        steps: ['Click **Answer again** under it, or **Duel** to let another model try.', 'Or use a bigger model (see **Give her a brain**).'],
      },
      {
        title: 'She is slow',
        steps: [
          'Models on your own computer are only as fast as the computer. Try a smaller one, such as **llama3.2**, or a free model in the cloud.',
          'Some models (such as Qwen3) think before every answer. Click **Workshop**, then **Vessels**, and turn off **Think before answering**: they answer at once.',
          'In the same place, set **Utility vessel** to a small model, so titles and suggestions do not wait on the big one.',
          'If two models are loaded at once, they may not fit in your graphics card: in Task Manager → Performance → GPU, **Shared GPU memory** rising while she answers means they spill over. Give the big model a shorter context, or load fewer models.',
        ],
        actions: [{ label: 'Open Workshop → Vessels', icon: 'chip', run: go('workshop', 'vessels') }],
      },
      {
        title: 'Check everything at once',
        steps: ['Click **Workshop**, then the **System** tab.', 'Look at the examination at the top. Each problem has its fix written next to it.'],
        actions: [{ label: 'Open Workshop → System', icon: 'sliders', run: go('workshop', 'system') }],
      },
      {
        title: 'Update Maria to the newest version',
        steps: [
          '**Windows:** press the **Windows key**, type **PowerShell**, press **Enter**, paste the line below and press **Enter**:',
          `\`${INSTALL_WINDOWS}\``,
          '**Mac or Linux:** open **Terminal**, paste the line below and press **Enter**:',
          `\`${INSTALL_UNIX}\``,
          'Her memories, notes and settings are kept.',
        ],
      },
      {
        title: 'Remove Maria',
        steps: [
          '**Windows:** in PowerShell, paste this and press **Enter**: `& ([scriptblock]::Create((irm https://raw.githubusercontent.com/KernelErlang/Maria/main/install.ps1))) -Uninstall`',
          '**Mac or Linux:** in Terminal, paste this and press **Enter**: `curl -fsSL https://raw.githubusercontent.com/KernelErlang/Maria/main/install.sh | sh -s -- --uninstall`',
          'Her memories and settings are kept, in case you return. To erase them too, delete her folders (Workshop → System shows where they are).',
        ],
      },
    ],
  },
];

function partEl(part, index) {
  return h('section', { class: 'guide-part' },
    h('h3', { class: 'guide-title' }, h('span', { class: 'guide-index' }, String(index + 1)), part.title),
    part.text ? h('div', { class: 'prose guide-text', html: renderMarkdown(part.text) }) : null,
    part.steps?.length ? h('ol', { class: 'guide-steps' }, ...part.steps.map((step) => h('li', { html: renderMarkdown(step) }))) : null,
    part.tip ? h('div', { class: 'guide-tip' }, iconEl('info'), h('div', { html: renderMarkdown(part.tip) })) : null,
    part.actions?.length ? h('div', { class: 'row wrap guide-actions' },
      ...part.actions.map((a) => button(a.label, a.run, { small: true, iconName: a.icon || 'chevronRight' }))) : null);
}

function renderTopic(id, body, s) {
  const topic = GUIDE.find((t) => t.id === id) || GUIDE[0];
  const index = GUIDE.indexOf(topic);
  const next = GUIDE[index + 1];
  body.append(
    h('div', { class: 'guide-lead prose', html: renderMarkdown(topic.lead) }),
    ...topic.parts.map(partEl),
    next ? h('div', { class: 'row guide-next' }, button(`Next: ${next.label}`, () => s.setTab(next.id), { kind: 'primary', iconName: 'chevronRight' })) : null);
  body.scrollTop = 0;
}

export function openGuide(topic) {
  return sheet({
    name: 'guide', title: 'HOW TO USE MARIA', sub: 'Every task, one small step at a time', iconName: 'scroll',
    tabs: GUIDE.map((t) => ({ id: t.id, label: t.label })), tab: topic, render: (tab, body, s) => renderTopic(tab, body, s),
  });
}
