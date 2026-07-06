import discord
from discord.ext import commands
from discord.ui import Button, View, Select
import asyncio
import random
import re

intents = discord.Intents.default()
intents.messages = True
intents.guilds = True
intents.message_content = True 
intents.members = True 
intents.dm_messages = True 

bot = commands.Bot(command_prefix='!', intents=intents)

# CONFIGURATION
WELCOME_CHANNEL_NAME = "welcome" 
AUTO_ROLE_NAME = "giveaway" 
MOD_ROLE_NAME = "Moderator"
TICKET_CATEGORY_NAME = "tickets"
LOG_CHANNEL_NAME = "apply-logs"

APPLICATION_QUESTIONS = [
    "1️⃣ What is your Discord username?",
    "2️⃣ How old are you?",
    "3️⃣ What is your timezone?",
    "4️⃣ Why do you want to join our staff team?",
    "5️⃣ Do you have any previous staff experience? If yes, where?",
    "6️⃣ How would you handle a user breaking the server rules?",
    "7️⃣ Why should we choose you over other applicants?"
]


# ==========================================
# BUTTONS FÜR DIE ADMINS (ACCEPT / DENY)
# ==========================================
class ApplicationReviewView(View):
    def __init__(self, applicant_id):
        super().__init__(timeout=None)
        self.applicant_id = applicant_id # Merkt sich, wem die Bewerbung gehört

    @discord.ui.button(label="🟩 Accept", style=discord.ButtonStyle.green, custom_id="accept_app_btn")
    async def accept_app(self, interaction: discord.Interaction, button: Button):
        guild = interaction.guild
        # Prüfen, ob der Klickende Admin-Rechte hat
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Only Administrators can accept applications!", ephemeral=True)
            return

        member = guild.get_member(self.applicant_id)
        mod_role = discord.utils.get(guild.roles, name=MOD_ROLE_NAME)

        if not mod_role:
            await interaction.response.send_message(f"❌ Error: Role '{MOD_ROLE_NAME}' not found on this server.", ephemeral=True)
            return

        # Buttons deaktivieren
        for item in self.children:
            item.disabled = True

        if member:
            try:
                await member.add_roles(mod_role, reason="Staff Application Accepted")
                await interaction.response.edit_message(content=f"✅ **Application Accepted!** {member.mention} is now a `{MOD_ROLE_NAME}`.", view=self)
                # Optionale DM an den User
                try: await member.send(f"🎉 Congratulations! Your staff application on **{guild.name}** was accepted! You received the `{MOD_ROLE_NAME}` role.")
                except discord.Forbidden: pass
            except discord.Forbidden:
                await interaction.response.send_message("❌ Bot lacks permissions to give the Moderator role. Check role hierarchy!", ephemeral=True)
        else:
            await interaction.response.edit_message(content="❌ The user has left the server. Granted no roles.", view=self)

    @discord.ui.button(label="🟥 Deny", style=discord.ButtonStyle.red, custom_id="deny_app_btn")
    async def deny_app(self, interaction: discord.Interaction, button: Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Only Administrators can deny applications!", ephemeral=True)
            return

        for item in self.children:
            item.disabled = True

        guild = interaction.guild
        member = guild.get_member(self.applicant_id)

        await interaction.response.edit_message(content="❌ **Application Denied.** No roles were changed.", view=self)
        
        # Optionale DM an den User
        if member:
            try: await member.send(f"💔 Unfortunately, your staff application on **{guild.name}** was denied. Better luck next time!")
            except discord.Forbidden: pass


# ==========================================
# APPY.BOT DM PROCESS
# ==========================================
async def start_dm_application(interaction: discord.Interaction):
    user = interaction.user
    guild = interaction.guild

    try:
        await user.send(f"👋 Hello {user.name}! You started the Staff Application for **{guild.name}**.\nI will now ask you {len(APPLICATION_QUESTIONS)} questions. Please answer them one by one.")
        await interaction.response.send_message("📬 Check your DMs! I've sent you the application questions.", ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message("❌ Error: I cannot send you a DM. Please open your Direct Messages in your privacy settings!", ephemeral=True)
        return

    answers = []
    def check(m):
        return m.author.id == user.id and isinstance(m.channel, discord.DMChannel)

    for question in APPLICATION_QUESTIONS:
        await user.send(f"\n**{question}**")
        try:
            msg = await bot.wait_for('message', check=check, timeout=600.0)
            answers.append(msg.content)
        except asyncio.TimeoutError:
            await user.send("⏰ Time expired. The application has been canceled.")
            return

    await user.send("✅ Thank you! Your application has been submitted and our team will review it shortly.")

    log_channel = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if not log_channel:
        mod_role = discord.utils.get(guild.roles, name=MOD_ROLE_NAME)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        if mod_role: overwrites[mod_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        log_channel = await guild.create_text_channel(LOG_CHANNEL_NAME, overwrites=overwrites)

    embed = discord.Embed(
        title="📄 New Staff Application",
        description=f"Submitted by: {user.mention} ({user.id})",
        color=discord.Color.purple()
    )
    for q, a in zip(APPLICATION_QUESTIONS, answers):
        clean_q = q.split(" ", 1)[1]
        clean_a = a[:1000] + "..." if len(a) > 1000 else a
        embed.add_field(name=f"❓ {clean_q}", value=clean_a, inline=False)

    embed.set_thumbnail(url=user.display_avatar.url)
    
    # Hier wird die Review-View mit den Knöpfen für die Admins übergeben!
    review_view = ApplicationReviewView(applicant_id=user.id)
    await log_channel.send(content=f"📝 **Review required for:** {user.mention}", embed=embed, view=review_view)


class ApplyHubView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="📩 Apply Here", style=discord.ButtonStyle.green, custom_id="start_apply_btn")
    async def start_apply(self, interaction: discord.Interaction, button: Button):
        await start_dm_application(interaction)


# ==========================================
# AUTOROLE, TICKETS & GIVEAWAY INTERNALS
# ==========================================
@bot.event
async def on_member_join(member):
    role = discord.utils.get(member.guild.roles, name=AUTO_ROLE_NAME)
    if role:
        try: await member.add_roles(role)
        except discord.Forbidden: pass
    channel = discord.utils.get(member.guild.text_channels, name=WELCOME_CHANNEL_NAME)
    if channel:
        embed = discord.Embed(title="Welcome! 🎉", description=f"Hello {member.mention}, welcome to **{member.guild.name}**!", color=discord.Color.green())
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text=f"You are member #{len(member.guild.members)}!")
        await channel.send(embed=embed)

class TicketSelect(Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Support", description="General help", emoji="🎫"),
            discord.SelectOption(label="Giveaway Claim", description="Claim your prize", emoji="🎁"),
            discord.SelectOption(label="Invite Claim", description="Claim invite rewards", emoji="📈")
        ]
        super().__init__(placeholder="Select a ticket type...", options=options, custom_id="ticket_select_menu")

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        mod_role = discord.utils.get(guild.roles, name=MOD_ROLE_NAME)
        if not mod_role: return
        overwrites = {guild.default_role: discord.PermissionOverwrite(read_messages=False), interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True), mod_role: discord.PermissionOverwrite(read_messages=True, send_messages=True)}
        category = discord.utils.get(guild.categories, name=TICKET_CATEGORY_NAME) or discord.utils.get(guild.categories, name=TICKET_CATEGORY_NAME.upper())
        channel = await guild.create_text_channel(f"{self.values[0].lower()}-{interaction.user.name}", overwrites=overwrites, category=category)
        await channel.send(f"{interaction.user.mention}, your {self.values[0]} ticket is open!", view=TicketControlView())
        await interaction.followup.send(f"Ticket created: {channel.mention}", ephemeral=True)

class TicketHubView(View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())

class TicketControlView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="📌 Claim", style=discord.ButtonStyle.blurple, custom_id="claim_ticket_btn")
    async def claim(self, interaction: discord.Interaction, button: Button):
        mod_role = discord.utils.get(interaction.guild.roles, name=MOD_ROLE_NAME)
        if mod_role in interaction.user.roles: await interaction.response.send_message(f"{interaction.user.mention} claimed this ticket!")
        else: await interaction.response.send_message("No permission.", ephemeral=True)

    @discord.ui.button(label="🔒 Close", style=discord.ButtonStyle.red, custom_id="close_ticket_btn")
    async def close(self, interaction: discord.Interaction, button: Button):
        mod_role = discord.utils.get(interaction.guild.roles, name=MOD_ROLE_NAME)
        giveaway_role = discord.utils.get(interaction.guild.roles, name=AUTO_ROLE_NAME)
        if (mod_role and mod_role in interaction.user.roles) or (giveaway_role and giveaway_role in interaction.user.roles):
            await interaction.response.send_message("Closing...")
            await asyncio.sleep(1)
            await interaction.channel.delete()

class GiveawayView(View):
    def __init__(self):
        super().__init__(timeout=None)
        self.participants = []

    @discord.ui.button(label="🎉 Join Giveaway", style=discord.ButtonStyle.green, custom_id="join_giveaway_btn")
    async def join_giveaway(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id in self.participants: await interaction.response.send_message("Already joined!", ephemeral=True)
        else:
            self.participants.append(interaction.user.id)
            button.label = f"🎉 Join Giveaway ({len(self.participants)})"
            await interaction.response.edit_message(view=self)
            await interaction.followup.send("Joined! 🍀", ephemeral=True)


# ==========================================
# COMMANDS
# ==========================================
@bot.event
async def on_ready():
    bot.add_view(TicketHubView())
    bot.add_view(TicketControlView())
    bot.add_view(GiveawayView()) 
    bot.add_view(ApplyHubView()) 
    print(f"Logged in as {bot.user.name} and ready.")

@bot.command()
@commands.has_permissions(administrator=True)
async def setup_apply(ctx):
    embed = discord.Embed(title="📝 Staff Applications Open", description="Click the button below and the bot will contact you in your DMs!", color=discord.Color.purple())
    await ctx.send(embed=embed, view=ApplyHubView())
    await ctx.message.delete()

@bot.command(name='giveaway')
@commands.has_permissions(manage_guild=True)
async def giveaway(ctx, time_str: str, *, prize: str):
    time_convert = {"s": 1, "m": 60, "h": 3600}
    match = re.match(r"^(\d+)([smh])$", time_str.lower())
    if not match: return
    duration = int(match.group(1)) * time_convert[match.group(2)]
    giveaway_role = discord.utils.get(ctx.guild.roles, name=AUTO_ROLE_NAME)
    role_ping = giveaway_role.mention if giveaway_role else f"@{AUTO_ROLE_NAME}"
    embed = discord.Embed(title="🎉 GIVEAWAY STARTED 🎉", description=f"**Prize:** {prize}\n\nReact below!\nTime remaining: **{time_str}**", color=discord.Color.gold())
    view = GiveawayView()
    giveaway_msg = await ctx.send(content=f"📢 {role_ping} New Giveaway!", embed=embed, view=view)
    await ctx.message.delete()
    await asyncio.sleep(duration)
    if not view.participants: await giveaway_msg.edit(content="🏁 Ended.", embed=discord.Embed(title="🎉 Ended 🎉", description="No one joined.", color=discord.Color.red()), view=None)
    else:
        winner = await bot.fetch_user(random.choice(view.participants))
        await giveaway_msg.edit(content="🏁 Ended.", embed=discord.Embed(title="🎉 Ended 🎉", description=f"**Winner:** {winner.mention} 🏆", color=discord.Color.green()), view=None)
        await ctx.send(f"Congratulations {winner.mention}! You won **{prize}**! 🥳")

@bot.command(name='rules')
@commands.has_permissions(administrator=True)
async def rules(ctx):
    embed = discord.Embed(title="📜 SERVER RULES", color=discord.Color.red())
    embed.add_field(name="🌐 Rules", value="1. Be respectful.\n2. No Hacking.\n3. No IRL Trading.")
    await ctx.send(embed=embed)
    await ctx.message.delete()

@bot.command()
@commands.has_permissions(administrator=True)
async def setup_hub(ctx):
    embed = discord.Embed(title="📩 Support Ticket System", description="Select a ticket type below.", color=discord.Color.blue())
    await ctx.send(embed=embed, view=TicketHubView())
    await ctx.message.delete()

@bot.command()
@commands.has_permissions(manage_messages=True)
async def purge(ctx, amount: int):
    await ctx.channel.purge(limit=amount + 1)

bot.run('')