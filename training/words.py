"""The phrases and names the simulated user draws from (see make_data.py)."""
# ruff: noqa: E501

from __future__ import annotations

import datetime
import random
import re

APPS = [
    "Chrome", "Spotify", "Notes", "Finder", "Slack", "Zoom", "Discord", "Telegram", "Photos",
    "Word", "Excel", "PowerPoint", "Outlook", "Teams", "Firefox", "Edge", "VLC", "Steam", "Figma",
    "Photoshop", "Notion", "Obsidian", "Terminal", "Settings", "Calculator", "Reminders", "Maps",
    "Preview", "Paint", "Notepad", "File Explorer", "VS Code", "PyCharm", "Xcode", "Docker",
    "Postman", "OBS", "Blender", "Premiere Pro", "iTunes", "Messages", "Mail", "Clock", "Camera",
    "Task Manager", "Signal", "Skype", "Trello", "Evernote", "Brave", "Audacity", "GarageBand",
]  # fmt: skip
OPEN = ["open {}", "launch {}", "start {}", "bring up {}", "fire up {}", "open up {}", "get {} open",
        "I need {}", "pull up {}", "show me {}", "can I have {} open", "let's use {}"]  # fmt: skip
QUIT = ["quit {}", "close {}", "shut {}", "exit {}", "kill {}", "get {} off my screen",
        "I'm done with {}", "close down {}", "end {}", "shut down {}"]  # fmt: skip
CLOSE_IT = ["close it", "shut it", "you can close that now", "okay close it again", "quit it",
            "never mind, close that", "I'm done with it"]  # fmt: skip

SITES = [
    ("YouTube", "youtube.com"), ("Gmail", "mail.google.com"), ("Instagram", "instagram.com"),
    ("Facebook", "facebook.com"), ("Twitter", "x.com"), ("Netflix", "netflix.com"),
    ("Wikipedia", "wikipedia.org"), ("Stack Overflow", "stackoverflow.com"),
    ("ChatGPT", "chatgpt.com"), ("Google Maps", "maps.google.com"), ("Pinterest", "pinterest.com"),
    ("Google Drive", "drive.google.com"), ("Google Docs", "docs.google.com"), ("Twitch", "twitch.tv"),
    ("WhatsApp Web", "web.whatsapp.com"), ("Flipkart", "flipkart.com"), ("eBay", "ebay.com"),
    ("Medium", "medium.com"), ("Quora", "quora.com"), ("Hacker News", "news.ycombinator.com"),
    ("BBC", "bbc.com"), ("Airbnb", "airbnb.com"), ("Booking", "booking.com"), ("Canva", "canva.com"),
    ("IMDb", "imdb.com"), ("Kaggle", "kaggle.com"), ("Coursera", "coursera.org"),
    ("Hugging Face", "huggingface.co"), ("GitLab", "gitlab.com"), ("Google Photos", "photos.google.com"),
    ("Yahoo", "yahoo.com"), ("Swiggy", "swiggy.com"), ("Zomato", "zomato.com"), ("Uber", "uber.com"),
    ("GitHub", "github.com"), ("LinkedIn", "linkedin.com"), ("Amazon", "amazon.com"),
]  # fmt: skip
OPEN_SITE = ["open {}", "go to {}", "take me to {}", "open the {} website", "pull up {}", "open {} in the browser",
             "open my {}", "bring up {}", "let me see {}", "open {} in a new tab", "go on {}", "load {}"]  # fmt: skip

SONGS = [
    ("Yellow", "Coldplay"), ("Fix You", "Coldplay"), ("Levitating", "Dua Lipa"), ("Believer", "Imagine Dragons"),
    ("Starboy", "The Weeknd"), ("Save Your Tears", "The Weeknd"), ("Perfect", "Ed Sheeran"), ("Closer", "The Chainsmokers"),
    ("Bad Guy", "Billie Eilish"), ("Hotel California", "Eagles"), ("Billie Jean", "Michael Jackson"),
    ("Smells Like Teen Spirit", "Nirvana"), ("Wonderwall", "Oasis"), ("Numb", "Linkin Park"), ("In the End", "Linkin Park"),
    ("Sunflower", "Post Malone"), ("Humble", "Kendrick Lamar"), ("God's Plan", "Drake"), ("Lose Yourself", "Eminem"),
    ("Tum Hi Ho", "Arijit Singh"), ("Kesariya", "Arijit Singh"), ("Channa Mereya", "Arijit Singh"), ("Jai Ho", "A. R. Rahman"),
    ("Kun Faya Kun", "A. R. Rahman"), ("Excuses", "AP Dhillon"), ("Pasoori", "Ali Sethi"), ("Dynamite", "BTS"),
    ("Thunderstruck", "AC/DC"), ("Hey Jude", "The Beatles"), ("Let It Be", "The Beatles"), ("Imagine", "John Lennon"),
    ("Cruel Summer", "Taylor Swift"), ("Anti-Hero", "Taylor Swift"), ("As It Was", "Harry Styles"), ("Viva La Vida", "Coldplay"),
    ("Counting Stars", "OneRepublic"), ("Take On Me", "a-ha"), ("Africa", "Toto"), ("Creep", "Radiohead"),
    ("Enter Sandman", "Metallica"), ("Halo", "Beyonce"), ("Umbrella", "Rihanna"), ("Havana", "Camila Cabello"),
    ("Faded", "Alan Walker"), ("Wake Me Up", "Avicii"), ("Titanium", "David Guetta"), ("Stay", "Justin Bieber"),
    ("Heat Waves", "Glass Animals"), ("Riptide", "Vance Joy"), ("Take Me to Church", "Hozier"), ("Flowers", "Miley Cyrus"),
    ("Superstition", "Stevie Wonder"), ("Dreams", "Fleetwood Mac"), ("Paint It Black", "The Rolling Stones"),
]  # fmt: skip
PLAY = [
    "play {}",
    "put on {}",
    "I want to hear {}",
    "play me {}",
    "start {}",
    "can we have {}",
    "throw on {}",
    "let's hear {}",
]
PLAY_ARTIST = ["play {}", "play some {}", "put on some {}", "play songs by {}", "play something by {}", "anything by {}",
               "I'm in the mood for {}", "let's listen to {}", "some {} please", "play a song from {}"]  # fmt: skip
MORE_BY = ["play more by them", "another one from the same artist", "something else by them", "more songs like that from the same artist",
           "play more from this artist", "play another of theirs", "more of them please", "another song by her", "more by the same guy"]  # fmt: skip
HISTORY_SONG = ["what was that song you played earlier", "what was the song from before", "which song did you put on earlier",
                "remind me what that track was", "what was that music earlier", "the song you played before, what was it",
                "what did you play for me earlier"]  # fmt: skip
HISTORY_VIDEO = [
    "what was that video earlier",
    "which video did you open before",
    "what did I watch on YouTube earlier",
]
HISTORY_SEARCH = [
    "what did you search for earlier",
    "what did I look up before",
    "what was I searching for",
]
HISTORY_ANY = ["what did we do earlier", "what did I ask you before", "what have you done today", "remind me what we did",
               "what was the last thing I asked you"]  # fmt: skip
NOW_SONG = ["what's playing", "what song is this", "what's this song", "what is this track", "what's on right now",
            "what are we listening to"]  # fmt: skip
NOW_LIST = [
    "what's on my shopping list",
    "read my shopping list",
    "what do I need to buy",
    "what's left on the list",
]

WHO_SINGS = ["who's this", "who is this by", "who's the singer", "what song is this", "what's this song called", "whose song is this",
             "who's the artist"]  # fmt: skip
MOODS = [
    ("chill music", "chill"), ("something mellow", "mellow"), ("focus music", "focus"), ("something for studying", "study"),
    ("rock", "rock"), ("some blues", "blues"), ("classical music", "classical"), ("party songs", "party"), ("something happy", "happy"),
    ("something sad", "sad"), ("sleep music", "sleep"), ("music for cooking", "cooking"), ("running music", "running"),
    ("gym music", "gym"), ("rain sounds", "rain sounds"), ("acoustic stuff", "acoustic"), ("Bollywood songs", "bollywood"),
    ("punjabi songs", "punjabi"), ("eighties music", "80s"), ("nineties hits", "90s hits"), ("romantic songs", "romantic"),
    ("road trip music", "road trip"), ("meditation music", "meditation"), ("hip hop", "hip hop"), ("some techno", "techno"),
    ("energetic music", "energetic"), ("dinner music", "dinner"), ("country music", "country"), ("ambient music", "ambient"),
    ("something to help me concentrate", "concentration"), ("some jazz piano", "jazz piano"), ("k-pop", "k-pop"),
    ("something motivating", "motivation"), ("morning music", "morning"), ("something soft", "soft"), ("indie songs", "indie"),
]  # fmt: skip
PLAY_MOOD = [
    "play {}",
    "put on {}",
    "I want {}",
    "play me {}",
    "can we get {}",
    "give me {}",
    "I feel like {}",
    "how about {}",
    "I could use {}",
]
ALBUMS = [("Parachutes", "Coldplay"), ("Thriller", "Michael Jackson"), ("Abbey Road", "The Beatles"), ("1989", "Taylor Swift"),
          ("Divide", "Ed Sheeran"), ("Nevermind", "Nirvana"), ("Hybrid Theory", "Linkin Park"), ("Rumours", "Fleetwood Mac"),
          ("Future Nostalgia", "Dua Lipa"), ("Starboy", "The Weeknd"), ("Evolve", "Imagine Dragons"), ("OK Computer", "Radiohead"),
          ("Views", "Drake"), ("Back in Black", "AC/DC"), ("Happier Than Ever", "Billie Eilish")]  # fmt: skip
LIBRARY = ["play my library", "play my saved songs", "put on my liked songs", "shuffle my library", "shuffle my saved songs",
           "play the songs I've liked", "play my favourites", "put my liked songs on shuffle"]  # fmt: skip

Args = dict[str, object]
CONTROLS: list[tuple[str, Args, list[str], str]] = [
    ("media_pause", {}, ["pause the song", "hold the music", "stop playing", "pause this", "stop the song", "music off", "cut the music",
                         "pause for a second", "stop it, I'm on a call"], "Paused."),
    ("media_resume", {}, ["resume the song", "keep playing", "start the music again", "unpause it", "play it again from where it stopped",
                          "carry on with the music", "music back on"], "Playing."),
    ("media_next", {}, ["next", "skip this song", "next track please", "I don't like this song", "not this one, next", "skip ahead",
                        "change the song", "something else, skip", "I'm bored of this song, next", "move on to the next one"], "Next song."),
    ("media_previous", {}, ["previous track", "go back a song", "play the last song again", "back one track", "what was before this, play that"],
     "Previous song."),
    ("system_volume_change", {"direction": "up"}, ["louder please", "turn it up a bit", "I can't hear it", "crank it up", "raise the volume",
                                                   "it's too quiet", "volume up a little", "make it louder", "increase the sound",
                                                   "up a bit", "little higher", "more volume", "bump it up", "slightly louder", "a notch up", "boost it"], "Volume 60 percent."),
    ("system_volume_change", {"direction": "down"}, ["turn it down a little", "lower the volume", "that's loud", "softer please", "my ears hurt",
                                                     "make it quieter", "reduce the sound", "volume down a bit", "keep it low",
                                                     "softer", "a little softer", "down a bit", "little lower", "slightly quieter", "a notch down", "bring it down", "less loud"], "Volume 40 percent."),
    ("system_mute", {"muted": True}, ["mute it", "mute the computer", "no sound please", "kill the sound", "go silent"], "Muted."),
    ("system_mute", {"muted": False}, ["unmute it", "sound back on", "turn the sound on again", "unmute the computer"], "Unmuted."),
]  # fmt: skip

TIMER = ["set a timer for {}", "timer {}", "{} timer", "start a {} timer", "count down {}", "time {} for me", "remind me in {}", "ping me in {}",
         "give me {}", "let me know in {}", "alarm in {}", "tell me when {} are up"]  # fmt: skip
REMINDERS = [("pasta", "set a pasta timer for {}"), ("tea", "tell me when the tea is ready in {}"), ("laundry", "remind me about the laundry in {}"),
             ("call mum", "remind me to call mum in {}"), ("meeting", "remind me about my meeting in {}"), ("eggs", "{} for the eggs"),
             ("stretch", "remind me to stretch in {}"), ("medicine", "remind me to take my medicine in {}"), ("nap", "I'm taking a nap, wake me in {}"),
             ("pizza", "pizza timer, {}"), ("break", "my break ends in {}, remind me"), ("workout", "workout timer {}")]  # fmt: skip

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]  # fmt: skip
_TENS = [
    "zero",
    "ten",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]


VERB = re.compile(
    r"(?i)(play|open|launch|start|put|set|turn|search|google|look|find|show|close|quit|text|message|call|send|book|order|take|"
    r"remind|pause|stop|skip|mute|give|tell|add|read|check|scroll|click|switch|make|pull|bring|go|lower|raise|shuffle)\b"
)


def number(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else "")
    return "one hundred" if n == 100 else str(n)


def duration(r: random.Random) -> tuple[str, int]:
    if r.random() < 0.15:
        return r.choice([("half an hour", 1800), ("an hour and a half", 5400), ("a minute", 60), ("a quarter of an hour", 900),
                         ("an hour", 3600), ("two and a half minutes", 150), ("90 seconds", 90), ("one hour and ten minutes", 4200),
                         ("three quarters of an hour", 2700), ("a couple of minutes", 120)])  # fmt: skip
    unit, size, options = r.choice([("second", 1, [10, 15, 20, 30, 45, 50]), ("minute", 60, [*range(1, 31), 35, 40, 45, 50, 55]),
                                    ("minute", 60, [*range(1, 31), 45]), ("hour", 3600, [1, 2, 3, 4, 5, 6, 8])])  # fmt: skip
    n = r.choice(options)
    return f"{number(n) if r.random() < 0.5 else n} {unit}{'s' if n != 1 else ''}", n * size


TOPICS = [
    "chicken curry recipe", "guitar lessons for beginners", "yoga for back pain", "champions league highlights", "how to tie a tie",
    "best budget phones", "electric cars", "react tutorial", "machine learning course", "cute puppies", "travel vlog japan", "ted talks",
    "stand up comedy", "space documentary", "minecraft builds", "chess openings", "how to fix a leaking tap", "home workout", "banana bread",
    "noise cancelling headphones", "cheap flights to london", "hotels in paris", "used cars near me", "standing desks", "coffee shops nearby",
    "resume templates", "java interview questions", "how to learn spanish", "bike repair", "drone footage norway", "formula one crash",
    "world war two documentary", "knitting for beginners", "how to invest money", "photoshop tutorial", "marvel trailer", "gaming laptops",
    "sourdough starter", "excel formulas", "meditation guide", "rust programming", "iphone tips", "visa requirements for canada",
    "butter chicken", "car reviews", "magic tricks", "street food india", "how to whistle", "best books this year", "plant care",
]  # fmt: skip
YT_PLAY = ["play a video about {}", "I want to watch {}", "put on a {} video", "watch {}", "play {} on youtube", "show me a video of {}",
           "let's watch {}", "play the first video on {}"]  # fmt: skip
YT_SEARCH = ["search youtube for {}", "find videos on {}", "look for {} on youtube", "show me youtube results for {}", "are there any videos about {}",
             "find some {} videos", "youtube {}"]  # fmt: skip
SEARCH = ["google {}", "search for {}", "look up {}", "search the web for {}", "can you google {}", "find me information about {}", "do a search for {}",
          "look online for {}", "search {} on google"]  # fmt: skip
CORRECT = ["no, I meant {}", "I said {}", "no no, {}", "sorry, {}", "not that, {}", "actually {}", "I meant {}", "wrong one, I want {}", "wait, {} instead",
           "that's not it, {}", "no {}", "make it {} instead"]  # fmt: skip
TIMER_CANCEL = ["cancel the timer", "stop the timer", "never mind the timer", "kill the timer", "I don't need the timer anymore",
                "scrap that timer", "turn off the timer", "cancel it", "actually cancel that timer", "forget the timer"]  # fmt: skip
TIMER_CANCEL_NAMED = ["cancel the {} timer", "stop the {} timer", "I don't need the {} timer anymore", "turn off the {} timer",
                      "the {} is done, cancel its timer"]  # fmt: skip
TIMER_CANCEL_ALL = [
    "cancel all my timers",
    "stop all the timers",
    "clear every timer",
    "get rid of all the timers",
]
TIMER_LEFT = ["how long is left", "how much time is left on the timer", "how's my timer doing", "any timers running",
              "how long have I got", "time left?", "what timers do I have", "how much longer"]  # fmt: skip
TIMER_LEFT_NAMED = [
    "how long till the {} is done",
    "how much time is left on the {} timer",
    "how's the {} timer doing",
]
TIMER_CHANGE = [
    "change the timer to {}",
    "make the timer {}",
    "switch the timer to {}",
    "can you change the timer to {}",
]
TIMER_CHANGE_NAMED = [
    "change the {} timer to {}",
    "make the {} timer {}",
    "set the {} timer to {} instead",
]

CORRECT_NUMBER = [
    "make it {}",
    "no, {}",
    "I said {}",
    "actually {}",
    "change it to {}",
    "sorry, {}",
    "wait, {} instead",
    "no make that {}",
    "not that, {}",
]
COMPLAIN = ["you didn't do it", "that didn't work", "nothing happened", "it's not there", "I don't see it", "but you didn't do that", "try again",
            "it didn't open", "why didn't you do it", "hello? nothing happened"]  # fmt: skip

WRONG_SONG = ["that's the wrong song", "stop, wrong song", "this isn't the song I asked for", "no no, stop that", "that's not what I wanted, stop",
              "wrong one, turn it off", "not this version, stop it", "stop, I didn't ask for this", "that isn't it, stop", "no, stop playing this"]  # fmt: skip
WHICH_ALBUM = ["which album is this on", "what's the album called", "what album is this", "which record is this from", "is this from an album",
               "what album has this song"]  # fmt: skip
ALBUM_OF = {
    "Levitating": "Future Nostalgia", "Bad Guy": "When We All Fall Asleep, Where Do We Go?", "Hotel California": "Hotel California",
    "Billie Jean": "Thriller", "Smells Like Teen Spirit": "Nevermind", "Wonderwall": "What's the Story Morning Glory", "Numb": "Meteora",
    "In the End": "Hybrid Theory", "Humble": "Damn", "God's Plan": "Scorpion", "Thunderstruck": "The Razors Edge", "Let It Be": "Let It Be",
    "Imagine": "Imagine", "Cruel Summer": "Lover", "Anti-Hero": "Midnights", "As It Was": "Harry's House", "Viva La Vida": "Viva la Vida",
    "Counting Stars": "Native", "Take On Me": "Hunting High and Low", "Africa": "Toto IV", "Creep": "Pablo Honey", "Enter Sandman": "the Black Album",
    "Halo": "I Am Sasha Fierce", "Umbrella": "Good Girl Gone Bad", "Havana": "Camila", "Wake Me Up": "True", "Titanium": "Nothing but the Beat",
    "Heat Waves": "Dreamland", "Take Me to Church": "Hozier", "Flowers": "Endless Summer Vacation", "Superstition": "Talking Book", "Dreams": "Rumours",
}  # fmt: skip
FILMS = ["Titanic", "Frozen", "The Lion King", "Top Gun", "Grease", "La La Land", "Rockstar", "Dilwale", "Barbie", "Guardians of the Galaxy", "Rocky",
         "Moana", "Lagaan", "Black Panther", "Dirty Dancing", "Aashiqui 2"]  # fmt: skip
FILM_SONG = ["play the song from {}", "play music from the movie {}", "put on the {} soundtrack", "play that track from the film {}",
             "I want the songs from {}"]  # fmt: skip
RECENT = [("last night's football match", "football match last night"), ("today's tennis highlights", "tennis highlights today"),
          ("yesterday's race", "race highlights yesterday"), ("this week's episode of the news quiz", "news quiz this week"),
          ("the latest boxing fight", "latest boxing fight"), ("last week's basketball game", "basketball game last week"),
          ("yesterday's press conference", "press conference yesterday"), ("the new trailer everyone's talking about", "new trailer")]  # fmt: skip
WATCH_RECENT = ["I want to watch {}", "can I see {}", "show me {}", "put on {}", "let me watch {}"]
NOT_DONE = [
    "you didn't {}",
    "but you forgot to {}",
    "you only did one, {}",
    "you still didn't {}",
    "what about the other thing, {}",
]

PLACES = [
    "Mumbai",
    "London",
    "Paris",
    "Tokyo",
    "Pune",
    "Dubai",
    "Berlin",
    "Chennai",
    "Sydney",
    "Toronto",
    "Hyderabad",
    "Singapore",
]
TEAMS = [
    "India",
    "Arsenal",
    "Real Madrid",
    "the Lakers",
    "Chelsea",
    "Mumbai Indians",
    "Barcelona",
    "Australia",
]
THINGS = [
    "bitcoin",
    "gold",
    "Apple stock",
    "petrol",
    "the dollar",
    "Tesla stock",
    "silver",
    "ethereum",
]


def live(r: random.Random) -> list[tuple[str, str]]:
    p, t, x = r.choice(PLACES), r.choice(TEAMS), r.choice(THINGS)
    return [
        (f"what's the weather in {p}", f"weather {p}"), (f"is it raining in {p}", f"weather {p}"), ("do I need an umbrella today", "weather today"),
        ("how hot is it outside", "temperature today"), (f"will it be sunny in {p} tomorrow", f"weather {p} tomorrow"),
        (f"did {t} win", f"{t} latest result"), (f"what's the {t} score", f"{t} score"), (f"when do {t} play next", f"{t} next match"),
        (f"how much is {x} right now", f"{x} price"), (f"what's the price of {x}", f"{x} price"), ("what's in the news", "news today"),
        ("any big news today", "news today"), (f"what's happening in {p}", f"{p} news"), (f"what time is it in {p}", f"time in {p}"),
        (f"how's the traffic in {p}", f"traffic {p}"), ("what movies are out", "movies in theatres now"), ("weather this weekend", "weather this weekend"),
    ]  # fmt: skip


PEOPLE = [
    "Priya",
    "my boss",
    "John",
    "dad",
    "my wife",
    "Rahul",
    "Sarah",
    "the team",
    "my brother",
    "my landlord",
]
_CANT = [
    ("text {p} that I'm late", "text {p}"), ("message {p}", "message {p}"), ("send {p} a whatsapp", "send {p} a whatsapp"), ("call {p}", "call {p}"),
    ("email {p} about tomorrow", "email {p}"), ("reply to {p}", "reply to {p}"), ("do I have any new emails", "check email"),
    ("read my messages", "read messages"), ("check my inbox", "check email"), ("what did {p} send me", "read messages"),
    ("scroll up", "scroll up"), ("scroll to the bottom", "scroll to the bottom"), ("go down the page", "scroll down"), ("click on that", "click something"),
    ("press the blue button", "click a button"), ("click on subscribe", "click subscribe"), ("select all the text", "select text"),
    ("type my address", "type text"), ("fill in this form", "fill in a form"), ("press enter", "press a key"),
    ("copy that", "copy text"), ("take a screenshot", "take a screenshot"), ("go back to the previous page", "go back a page"), ("zoom in", "zoom in"),
    ("close this tab", "close a tab"), ("what's on my screen", "read the screen"), ("summarise this page", "read the page"),
    ("book a table for two", "book a table"), ("book me a cab", "book a cab"), ("get me a train ticket to {c}", "book a train ticket"),
    ("reserve a hotel in {c}", "book a hotel"), ("book flights to {c}", "book a flight"), ("buy me some headphones", "buy headphones"),
    ("order some groceries", "order groceries"), ("pay my electricity bill", "pay a bill"), ("send {p} fifty dollars", "send money"),
    ("turn on the fan", "control the fan"), ("switch off the TV", "control the TV"), ("set the thermostat to 21", "control the thermostat"),
    ("lock the front door", "control the door lock"), ("start the vacuum", "control the vacuum"), ("make me a coffee", "make coffee"),
    ("turn up the heating", "control the heating"), ("switch on the bedroom lamp", "control a lamp"), ("turn the AC off", "control the AC"),
    ("restart my computer", "restart the computer"), ("turn on bluetooth", "change bluetooth"), ("make the screen brighter", "change brightness"),
    ("connect to the wifi", "change wifi"), ("delete that file", "delete a file"), ("rename this folder", "rename a folder"),
    ("put a meeting in my calendar for three", "add a calendar event"),
    ("cancel my subscription", "cancel a subscription"), ("post this on instagram", "post online"), ("record my screen", "record the screen"),
    ("print this document", "print"), ("edit this photo", "edit a photo"), ("translate this page", "translate the page"), ("stop the timer", "cancel a timer"),
    ("how long is left on the timer", "check the timer"), ("join my meeting", "join a meeting"), ("play a game with me", "play a game"),
]  # fmt: skip


def unsupported(r: random.Random) -> tuple[str, str]:
    said, request = r.choice(_CANT)
    names = {"p": r.choice(PEOPLE), "c": r.choice(PLACES)}
    return said.format(**names), request.format(**names)


CAPITALS = [("France", "Paris"), ("Japan", "Tokyo"), ("Canada", "Ottawa"), ("Brazil", "Brasilia"), ("Egypt", "Cairo"), ("Spain", "Madrid"),
            ("Italy", "Rome"), ("Germany", "Berlin"), ("Kenya", "Nairobi"), ("Turkey", "Ankara"), ("Norway", "Oslo"), ("Thailand", "Bangkok"),
            ("Peru", "Lima"), ("Greece", "Athens"), ("Portugal", "Lisbon"), ("Nepal", "Kathmandu"), ("Vietnam", "Hanoi"), ("Poland", "Warsaw"),
            ("Argentina", "Buenos Aires"), ("South Korea", "Seoul"), ("Switzerland", "Bern"), ("Ireland", "Dublin")]  # fmt: skip

FACTS = [
    ("why is the sky blue", "Air scatters blue light from the sun more than other colours, so the sky looks blue."),
    ("how tall is mount everest", "Mount Everest is about 8,849 metres tall."), ("who wrote hamlet", "William Shakespeare wrote Hamlet."),
    ("how many planets are there", "There are eight planets in our solar system."), ("what's the biggest planet", "Jupiter is the biggest planet."),
    ("who painted the mona lisa", "Leonardo da Vinci painted the Mona Lisa."), ("how many bones are in the human body", "An adult has 206 bones."),
    ("what's the largest ocean", "The Pacific is the largest ocean."), ("what's the longest river", "The Nile is usually named the longest river, though some measure the Amazon as longer."),
    ("who invented the telephone", "Alexander Graham Bell is credited with inventing the telephone."), ("how fast is light", "Light travels about 300,000 kilometres a second."),
    ("what does cpu stand for", "CPU stands for central processing unit."), ("what does html stand for", "HTML stands for hypertext markup language."),
    ("what does ram mean", "RAM is random access memory, the short-term memory a computer uses while it works."),
    ("what's a database", "A database is an organised store of information that programs can search and update quickly."),
    ("what is machine learning", "It's teaching computers to find patterns in examples instead of following fixed rules."),
    ("explain blockchain simply", "It's a shared list of records that many computers keep a copy of, so nobody can quietly change it."),
    ("what's inflation", "Inflation is when prices rise over time, so the same money buys less."), ("what is gravity", "Gravity is the pull that objects with mass have on each other."),
    ("how do planes fly", "The wings push air downwards as the plane moves forward, and that pushes the plane up."),
    ("why do cats purr", "Cats usually purr when they're content, and sometimes to calm themselves."), ("how many continents are there", "There are seven continents."),
    ("when did world war two end", "World War Two ended in 1945."), ("who was the first man on the moon", "Neil Armstrong, in 1969."),
    ("what's the chemical symbol for gold", "The symbol for gold is A U."), ("how many days in a leap year", "A leap year has 366 days."),
    ("what's the smallest country", "Vatican City is the smallest country."), ("what language do they speak in brazil", "People in Brazil speak Portuguese."),
    ("how long do you boil an egg", "About six minutes for a soft yolk, and ten for a hard one."), ("what temperature does water boil at", "Water boils at 100 degrees Celsius at sea level."),
    ("what's the meaning of ubiquitous", "Ubiquitous means found everywhere."), ("how do you spell necessary", "It's N, E, C, E, S, S, A, R, Y."),
    ("what's the opposite of ancient", "Modern."), ("who discovered penicillin", "Alexander Fleming discovered penicillin in 1928."),
    ("what's photosynthesis", "It's how plants use sunlight to turn water and carbon dioxide into food."), ("is a tomato a fruit", "Yes, botanically a tomato is a fruit."),
    ("how many people live on earth", "A little over eight billion people."), ("what's the fastest animal", "The peregrine falcon in a dive, and the cheetah on land."),
    ("who is albert einstein", "Einstein was a physicist best known for the theory of relativity."), ("what's a black hole", "It's a region where gravity is so strong that not even light can escape."),
    ("when was the eiffel tower built", "The Eiffel Tower was finished in 1889."), ("what's the currency of japan", "Japan uses the yen."),
    ("how big is the sun", "The sun is about 109 times as wide as the Earth."), ("how far is mars", "It varies, but about 225 million kilometres on average."),
    ("what is an algorithm", "An algorithm is a set of steps for solving a problem."), ("how much water should I drink", "Around two litres a day suits most adults, and more when it's hot."),
    ("give me a fun fact", "Octopuses have three hearts."), ("tell me something interesting", "Honey never spoils. Pots of it found in ancient tombs were still edible."),
    ("suggest a hobby", "Try sketching. All you need is a pencil and ten minutes a day."), ("what should I cook tonight", "How about a quick pasta with garlic, chilli and olive oil?"),
    ("tell me a riddle", "What gets wetter the more it dries? A towel."), ("make me laugh", "I told my computer I needed a break, and it said no problem, it would go to sleep."),
    ("another joke", "Why did the scarecrow win an award? He was outstanding in his field."), ("say something nice", "You're doing better than you think."),
]  # fmt: skip
ASK = ["{}", "{}", "{}", "do you know {}", "tell me, {}", "quick question, {}"]


def fact(r: random.Random) -> tuple[str, str]:
    kind = r.random()
    if kind < 0.35:
        a, b = r.randint(2, 99), r.randint(2, 30)
        op = r.choice("+-*%/")
        if op == "+":
            return r.choice(
                (f"what's {a} plus {b}", f"add {a} and {b}", f"{a} plus {b}")
            ), f"{a} plus {b} is {a + b}."
        if op == "-":
            a, b = max(a, b), min(a, b)
            return r.choice(
                (f"what's {a} minus {b}", f"{a} minus {b}", f"take {b} away from {a}")
            ), f"{a} minus {b} is {a - b}."
        if op == "*":
            a = r.randint(2, 20)
            return r.choice(
                (
                    f"what's {a} times {b}",
                    f"{a} multiplied by {b}",
                    f"{number(a)} times {number(b)}",
                )
            ), f"{a} times {b} is {a * b}."
        if op == "/":
            a = r.randint(2, 20)
            return f"what's {a * b} divided by {b}", f"{a * b} divided by {b} is {a}."
        p, of = r.choice((5, 10, 20, 25, 30, 40, 50, 60, 75)), r.choice(range(20, 1001, 20))
        value = p * of / 100
        return r.choice(
            (f"what's {p} percent of {of}", f"{p}% of {of}", f"how much is {p} percent of {of}")
        ), f"{p} percent of {of} is {value:g}."
    if kind < 0.5:
        n = r.randint(2, 40)
        q, v, u = r.choice([(f"how many grams in {n} kilos", n * 1000, "grams"), (f"how many minutes in {n} hours", n * 60, "minutes"),
                            (f"how many metres in {n} kilometres", n * 1000, "metres"), (f"how many inches in {n} feet", n * 12, "inches"),
                            (f"{n} weeks in days", n * 7, "days"), (f"how many centimetres is {n} inches", round(n * 2.54, 1), "centimetres"),
                            (f"convert {n} miles to kilometres", round(n * 1.609, 1), "kilometres"),
                            (f"what's {n} celsius in fahrenheit", round(n * 1.8 + 32, 1), "degrees Fahrenheit")])  # fmt: skip
        return q, f"That's {v:g} {u}." if v < 100_000 else f"That's {v:,} {u}."
    q, a_ = r.choice(FACTS)
    return (
        q
        if q.startswith(("give", "tell", "suggest", "make", "another", "say", "explain"))
        else r.choice(ASK).format(q)
    ), a_


SMALL_TALK = [
    (["how are you", "how's your day", "you good?", "how are things"], ["I'm doing well, thanks. What can I do for you?", "All good here. How about you?", "Great, thanks for asking."]),
    (["hello", "hi", "hi there", "hey Tommy", "good afternoon", "yo"], ["Hi! What can I do for you?", "Hello! How can I help?", "Hey there!"]),
    (["good night", "I'm going to bed"], ["Good night, sleep well.", "Sleep well!"]),
    (["you're awesome", "good job", "well done Tommy", "I love you", "you're the best"], ["Thank you, that's kind of you.", "Happy to help!", "That made my day."]),
    (["what's your name", "what are you", "are you Siri", "introduce yourself", "who am I talking to"], ["I'm Tommy, your voice assistant.", "I'm Tommy. I can play music, open apps, set timers, take notes and look things up."]),
    (["are you human", "are you real", "are you a robot"], ["No, I'm Tommy, a voice assistant.", "I'm software, but a friendly one."]),
    (["who made you", "who built you"], ["I was built to be your own assistant.", "My developer built me to help you by voice."]),
    (["you're stupid", "you're useless", "that was bad", "you keep getting it wrong"], ["Sorry about that. Tell me what you need and I'll try again.", "Sorry. What would you like me to do?"]),
    (["I'm bored", "I'm tired", "I had a bad day", "I'm stressed"], ["Sorry to hear that. Want some music?", "That sounds rough. Shall I play something relaxing?"]),
    (["what's your favourite colour", "what's your favourite food", "do you sleep", "do you have feelings"], ["I don't have one, but I like hearing about yours.", "Not really, I'm software. I'm always ready to help, though."]),
    (["what else can you do", "what are you able to do", "how can you help me"], ["I can play music, open apps and websites, set timers and reminders, take notes, change the volume, search, and answer questions."]),
    (["I'm home", "I'm back", "guess what"], ["Welcome back!", "Good to hear from you. What's up?"]),
]  # fmt: skip

GARBLE_WORDS = ["table", "river", "because", "under", "green", "seven", "the", "was", "of", "my", "orange", "window", "slowly", "if", "button", "but", "twelve", "paper", "near", "walking", "cloud", "than", "his", "spoon", "maybe", "left", "around", "kitchen", "for", "when", "bright", "almost", "towards"]  # fmt: skip
GARBLED = ["and then the", "his letter", "of the same", "the one with", "in the about", "because he was", "to the of", "they were going", "that her",
           "which is the", "yes but the other", "it was a", "from the", "so he said", "a little of", "you know the", "the green if", "their picture", "his bag", "her friend", "my letter", "our dinner",
           "the message", "a chair", "their phone call", "your picture", "two of the", "some of his", "her car was", "the other day"]  # fmt: skip


def garble(r: random.Random) -> str:
    return (
        r.choice(GARBLED) if r.random() < 0.5 else " ".join(r.sample(GARBLE_WORDS, r.randint(2, 5)))
    )


# Nothing Tommy keeps could answer these.
PERSONAL = ["what's my name", "what did I do yesterday", "who is my best friend", "how old am I", "where do I live", "what's my favourite song",
            "what did I eat this morning", "where do I work", "what did I say yesterday", "am I late"]  # fmt: skip
# A note could answer these: look, and say so if there's none.
LOOKUP = [("where did I leave my keys", "keys"), ("what's my wifi password", "wifi password"), ("what's my dog called", "dog"),
          ("when's my anniversary", "anniversary"), ("what's my phone number", "phone number"), ("where did I park", "park"),
          ("what's the door code", "door code"), ("when is my birthday", "birthday"), ("what's my locker number", "locker")]  # fmt: skip
DONT_KNOW = [
    "I don't know that, sorry.",
    "Sorry, I don't know that about you.",
    "I don't have a way to know that.",
]
SETTLED = [
    "okay that works",
    "that's better",
    "good enough",
    "that's the one",
    "yes that's right",
    "much better",
    "okay that's fine",
]
VAGUE = [
    (["open something", "open an app", "start a program", "launch an app for me", "open that thing"], "Which app should I open?", "app"),
    (["play something", "put a song on", "I want to hear a song", "play that song", "play the one I like", "play this", "put that on", "start it playing",
      "play the other one", "play that thing", "play the one from before", "play this one for me", "put something on"], "What would you like to hear?", "song"),
    (["start a timer", "I need a timer", "set an alarm", "time this", "remind me later"], "How long should I set it for?", "timer"),
    (["search for something", "look something up", "google something for me", "find something"], "What should I search for?", "search"),
]  # fmt: skip
MISHEARD = [("the weeknd", "the weekend"), ("coldplay", "cold play"), ("arijit", "arajit"), ("liked songs", "light songs"), ("vs code", "versus code"),
            ("unmute", "on mute"), ("pause", "pores"), ("whatsapp", "what's up"), ("dua lipa", "do a lipa"), ("spotify", "spot if I"), ("notion", "ocean app")]  # fmt: skip


def date(r: random.Random) -> str:
    d = datetime.date(2026, 1, 1) + datetime.timedelta(days=r.randrange(1200))
    return f"{d:%A}, {d.day} {d:%B %Y}"


# ------------------------------------------------------------------ notes, lists, reminders
# (the note, words that find it again: every one of them is in the note)
NOTES = [("the wifi password for the office is bluefish22", "wifi password"), ("the spare key is under the blue pot", "spare key"),
         ("the bike lock combination is 5023", "bike lock"), ("Anna's flight lands at 6:40", "Anna's flight"), ("my locker number is 318", "locker"),
         ("the meeting moved to room B", "meeting"), ("Dev takes his coffee black", "Dev"), ("the car insurance renews in March", "car insurance"),
         ("I owe Sam twenty dollars", "Sam"), ("the dentist's number is 555 0192", "dentist"), ("the hotel booking reference is QX7741", "hotel booking"),
         ("Leo's shoe size is 34", "shoe size"), ("the boiler was serviced in October", "boiler"), ("the recipe needs two cups of flour", "recipe"),
         ("we agreed to launch on the 14th", "launch"), ("Priya's birthday is on the 9th of June", "Priya's birthday"),
         ("the landlord's email is on the lease", "landlord"), ("the router restarts if you hold the button for ten seconds", "router"),
         ("I left the umbrella at Rahul's", "umbrella"), ("the gym closes at ten on Sundays", "gym"),
         ("an idea for the blog: a post about home workouts", "blog"), ("the parcel tracking number is 7781 2290", "parcel")]  # fmt: skip
NOTE_ADD = ["note that {}", "make a note that {}", "jot down that {}", "write down that {}", "remember that {}", "take a note, {}", "save a note: {}",
            "note: {}", "can you remember that {}", "put in my notes that {}", "add a note that {}", "keep a note that {}"]  # fmt: skip
NOTE_RECALL = ["what did I note about {}", "look up {} in my notes", "check my notes for {}", "what was that note about {}", "find my note about {}",
               "anything in my notes about {}"]  # fmt: skip
NOTE_LIST = ["what notes do I have", "read my notes back", "what have I written down", "go through my notes", "any notes?", "tell me my notes",
             "what's in my notes", "list my notes"]  # fmt: skip
NOTE_UNDO = ["delete that", "scrap that", "remove that", "forget that", "never mind, delete it", "take that out", "undo that", "no, delete that one"]  # fmt: skip
NOTE_DELETE = ["delete the note about {}", "remove my note about {}", "get rid of the note about {}", "I don't need the note about {} any more"]  # fmt: skip

LIST_ITEMS = {"shopping": ["milk", "eggs", "bread", "coffee", "bananas", "dish soap", "batteries", "tomatoes", "olive oil", "cheese", "toothpaste",
                           "pasta", "apples", "paper towels", "butter", "oats"],
              "to do": ["fix the shelf", "pay the gas bill", "email the landlord", "clean the garage", "renew the car tax", "book a haircut"],
              "packing": ["passport", "phone charger", "sunscreen", "headphones", "swimsuit", "adapter plug"]}  # fmt: skip
LIST_SAID = {
    "shopping": ["shopping", "shopping", "grocery"],
    "to do": ["to do", "to-do"],
    "packing": ["packing"],
}
LIST_ADD = ["add {i} to my {l} list", "put {i} on the {l} list", "{i} on the {l} list please", "add {i} to the {l} list",
            "can you add {i} to my {l} list", "stick {i} on my {l} list"]  # fmt: skip
ADD_SHOPPING = ["we need {i}, add that to the {l} list", "we're out of {i}, put it on the {l} list"]
LIST_MORE = ["and {}", "oh and {} too", "also {}", "{} as well", "add {} too", "plus {}"]
LIST_GOT = ["cross off {}", "take {} off the list", "remove {} from the list", "tick off {}"]
GOT_SHOPPING = ["I've got the {}", "I bought the {}", "got the {}", "picked up the {}"]
LIST_SHOW = [
    "what's on my {} list",
    "read my {} list",
    "read me the {} list",
    "what's left on the {} list",
    "what's on the {} list",
]
SHOW_SHOPPING = ["what do I need to buy", "what do we need from the shop", "what's left to buy"]

TASKS = ["call the dentist", "pay the electricity bill", "book the car service", "send the invoice", "pick up the dry cleaning",
         "buy a birthday card for Mum", "take the bins out", "check in for my flight", "return the library books", "cancel the gym trial",
         "back up my laptop", "order printer ink", "reply to Priya's email", "move the car", "feed the cat", "submit my timesheet"]  # fmt: skip
DAYS = [
    "tomorrow",
    "tomorrow",
    "today",
    "on Friday",
    "on Monday",
    "next Tuesday",
    "on Saturday",
    "Sunday",
    "on Wednesday",
]
PART_OF_DAY = [
    "tomorrow morning",
    "this evening",
    "tonight",
    "Friday afternoon",
    "Monday morning",
    "this afternoon",
    "Saturday evening",
]
REMIND = ["remind me to {t} {w}", "remind me {w} to {t}", "set a reminder to {t} {w}", "{w}, remind me to {t}", "can you remind me to {t} {w}",
          "add a reminder to {t} {w}", "I need to {t} {w}, remind me"]  # fmt: skip
REMIND_NO_TIME = ["remind me to {}", "set a reminder to {}", "I need a reminder to {}", "make sure I remember to {}", "I mustn't forget to {}",
                  "add a reminder to {}"]  # fmt: skip
NEW_DAY = ["make it {}", "actually {}", "no, {}", "change it to {}", "sorry, {} instead"]
REMINDER_SHOW = ["what are my reminders", "any reminders?", "read my reminders", "what do I have to remember", "what have I got coming up",
                 "list my reminders", "do I have any reminders"]  # fmt: skip
REMINDER_DONE = ["tick off the reminder to {}", "mark the reminder to {} as done", "the reminder to {} can go, it's done",
                 "I'm done with the reminder to {}"]  # fmt: skip

NOTE_START = ["take notes", "start taking notes", "I'm going to dictate", "can you take down some notes", "I want to note a few things down",
              "let me dictate something", "get ready to write some points down", "write this down for me", "take down what I say",
              "I'll give you some points to write down", "notes mode", "start a note, I'll dictate"]  # fmt: skip
FINISH = ["done", "that's all", "I'm done", "finished", "that's it"]
DICTATED = ["the budget is due Friday", "hire two more designers", "the client wants a demo", "move the launch to spring", "fix the login bug first",
            "ask Sam about the contract", "book the venue for the offsite"]  # fmt: skip
READ_BACK = [
    "read those back",
    "what did I just say",
    "read me what you wrote",
    "go over those again",
    "read them out",
    "can you read the notes back",
]

# Too specific for a small model to know: a year and a name. Search instead of guessing.
EVENTS = ["Tour de France", "Wimbledon men's final", "Booker Prize", "Eurovision Song Contest", "Nobel Prize in Chemistry", "Ballon d'Or",
          "Australian Open women's final", "best picture Oscar", "Super Bowl", "Monaco Grand Prix"]  # fmt: skip
LEADERS = [("prime minister", "Australia"), ("president", "Brazil"), ("prime minister", "Canada"), ("president", "Kenya"), ("chancellor", "Germany"),
           ("prime minister", "Italy"), ("president", "South Korea")]  # fmt: skip
TOWNS = ["Pune", "Leeds", "Porto", "Kraków", "Adelaide", "Nagoya", "Denver", "Ghent"]


def obscure(r: random.Random) -> tuple[str, str]:
    """(question, search words)."""
    year = r.randint(1960, 2023)
    kind = r.random()
    if kind < 0.45:
        event = r.choice(EVENTS)
        said = r.choice(("who won the {y} {e}", "who won the {e} in {y}", "{y} {e} winner"))
        return said.format(y=year, e=event), f"{year} {event} winner"
    if kind < 0.75:
        role, country = r.choice(LEADERS)
        said = r.choice(
            ("who was the {r} of {c} in {y}", "who was {c}'s {r} in {y}", "{c} {r} in {y}")
        )
        return said.format(r=role, c=country, y=year), f"{country} {role} {year}"
    town = r.choice(TOWNS)
    said = r.choice(
        ("what was the population of {t} in {y}", "how many people lived in {t} in {y}")
    )
    return said.format(t=town, y=year), f"{town} population {year}"
