# The Opa card

## Set up, once

    git clone https://github.com/hf7y/opa-yoto
    sh opa-yoto/opa.sh

1. Open the link it prints and sign in to Yoto. If the last page doesn't load,
   copy its address into the terminal.
2. Put a Make Your Own card in the player when it asks. The Welcome Card works.

## Add a story

    sh opa-yoto/opa.sh "Pirate ship.m4a"

The newest story plays first and the older ones stay. The kids turn the dial to
pick. Take the card out of the player and put it back in to get the new one.

    sh opa-yoto/opa.sh list
    sh opa-yoto/opa.sh remove 3

## Opa's faces

The file's name picks the face: a word like pirate, night, wizard, king, space,
christmas or birthday puts a hat on Opa. The words are the file names in
`faces/`. Without one of those words it's plain Opa, or Santa Opa on December 25;
the hat goes on or off the next time you run `sh opa.sh`. For your own picture, put a PNG beside the story with the same name.

Recordings go to your own Yoto account, not into this repo. The sign-in stays on
this computer, in ~/.config/opa-yoto/.
