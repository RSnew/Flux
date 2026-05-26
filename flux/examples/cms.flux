// ════════════════════════════════════════════════════════════
// FluxCMS — 基于 Flux 语言的内容管理系统
// 运行: flux run examples/cms.flux
// 访问: http://localhost:3000/admin
// ════════════════════════════════════════════════════════════

// ── 配置 ────────────────────────────────────────────────────
conf PORT = 3000
conf DATA_DIR = "/tmp/flux_cms"
conf POSTS_DIR = "/tmp/flux_cms/posts"
conf CATS_DIR = "/tmp/flux_cms/categories"
conf USERS_DIR = "/tmp/flux_cms/users"
conf SECRET = "flux-cms-2024-secret"

// ── 初始化目录 ──────────────────────────────────────────────
File.mkdir(DATA_DIR)
File.mkdir(POSTS_DIR)
File.mkdir(CATS_DIR)
File.mkdir(USERS_DIR)

// ── Token 存储 ──────────────────────────────────────────────
var tokenStore = Map()

// ── 工具函数 ────────────────────────────────────────────────

func ok(data) {
    var r = Map()
    r["success"] = true
    r["data"] = data
    return Json.stringify(r)
}

func okList(data, total) {
    var r = Map()
    r["success"] = true
    r["data"] = data
    r["total"] = total
    return Json.stringify(r)
}

func err(msg) {
    var r = Map()
    r["success"] = false
    r["error"] = msg
    return Json.stringify(r)
}

func hashPwd(password) {
    return Crypto.sha256(password + SECRET)
}

func makeToken(username) {
    return Crypto.sha256(username + str(Time.now()) + SECRET)
}

func slugify(text) {
    var s = text.lower()
    s = String.replace(s, " ", "-")
    s = String.replace(s, "  ", "-")
    return s
}

func auth(req) {
    var headers = req["headers"]
    if headers.has("authorization") == false {
        return null
    }
    var h = headers["authorization"]
    if String.startsWith(h, "Bearer ") == false {
        return null
    }
    var token = String.slice(h, 7)
    if tokenStore.has(token) {
        return tokenStore[token]
    }
    return null
}

// ── 存储层 ──────────────────────────────────────────────────

func saveEntity(dir, id, data) {
    File.write(dir + "/" + id + ".json", Json.stringify(data))
}

func loadEntity(dir, id) {
    var path = dir + "/" + id + ".json"
    if File.exists(path) == false { return null }
    return Json.parse(File.read(path))
}

func removeEntity(dir, id) {
    var path = dir + "/" + id + ".json"
    if File.exists(path) {
        File.delete(path)
        return true
    }
    return false
}

func listEntities(dir) {
    var files = File.listDir(dir)
    var result = []
    for f in files {
        if String.endsWith(f, ".json") {
            var content = File.read(dir + "/" + f)
            result.push(Json.parse(content))
        }
    }
    return result
}

// ── 认证 API ────────────────────────────────────────────────

func handleLogin(req) {
    var body = Json.parse(req["body"])
    var username = body["username"]
    var password = body["password"]
    if username == null { return err("username required") }
    if password == null { return err("password required") }

    var users = listEntities(USERS_DIR)
    var found = null
    for u in users {
        if u["username"] == username {
            found = u
        }
    }
    if found == null { return err("invalid credentials") }
    if found["passwordHash"] != hashPwd(password) {
        return err("invalid credentials")
    }

    var token = makeToken(username)
    var info = Map()
    info["userId"] = found["id"]
    info["username"] = found["username"]
    info["role"] = found["role"]
    tokenStore[token] = info

    var data = Map()
    data["token"] = token
    var userInfo = Map()
    userInfo["id"] = found["id"]
    userInfo["username"] = found["username"]
    userInfo["role"] = found["role"]
    data["user"] = userInfo
    return ok(data)
}

// ── 文章 API ────────────────────────────────────────────────

func handleGetPosts(req) {
    var posts = listEntities(POSTS_DIR)
    var query = req["query"]

    if query.has("status") {
        var status = query["status"]
        var filtered = []
        for p in posts {
            if p["status"] == status {
                filtered.push(p)
            }
        }
        posts = filtered
    }

    if query.has("category") {
        var cat = query["category"]
        var filtered = []
        for p in posts {
            if p["category"] == cat {
                filtered.push(p)
            }
        }
        posts = filtered
    }

    if query.has("q") {
        var keyword = query["q"].lower()
        var filtered = []
        for p in posts {
            if p["title"].lower().contains(keyword) {
                filtered.push(p)
            }
        }
        posts = filtered
    }

    return okList(posts, posts.len())
}

func handleGetPost(req) {
    var id = req["params"]["id"]
    var post = loadEntity(POSTS_DIR, id)
    if post == null { return err("post not found") }
    return ok(post)
}

func handleCreatePost(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var body = Json.parse(req["body"])
    var id = Crypto.uuid()
    var now = Time.now()

    var post = Map()
    post["id"] = id
    post["title"] = body["title"]
    post["slug"] = slugify(body["title"])
    post["content"] = body["content"]
    post["excerpt"] = body["excerpt"]
    post["category"] = body["category"]
    post["tags"] = body["tags"]
    post["status"] = body["status"]
    post["author"] = user["username"]
    post["createdAt"] = now
    post["updatedAt"] = now

    if post["status"] == null { post["status"] = "draft" }
    if post["tags"] == null { post["tags"] = [] }
    if post["excerpt"] == null { post["excerpt"] = "" }

    saveEntity(POSTS_DIR, id, post)
    log.info("Post created: " + post["title"])
    return ok(post)
}

func handleUpdatePost(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var id = req["params"]["id"]
    var post = loadEntity(POSTS_DIR, id)
    if post == null { return err("post not found") }

    var body = Json.parse(req["body"])

    if body.has("title") {
        post["title"] = body["title"]
        post["slug"] = slugify(body["title"])
    }
    if body.has("content") { post["content"] = body["content"] }
    if body.has("excerpt") { post["excerpt"] = body["excerpt"] }
    if body.has("category") { post["category"] = body["category"] }
    if body.has("tags") { post["tags"] = body["tags"] }
    if body.has("status") { post["status"] = body["status"] }
    post["updatedAt"] = Time.now()

    saveEntity(POSTS_DIR, id, post)
    log.info("Post updated: " + post["title"])
    return ok(post)
}

func handleDeletePost(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var id = req["params"]["id"]
    if removeEntity(POSTS_DIR, id) {
        log.info("Post deleted: " + id)
        return ok("deleted")
    }
    return err("post not found")
}

// ── 分类 API ────────────────────────────────────────────────

func handleGetCategories(req) {
    var cats = listEntities(CATS_DIR)
    return okList(cats, cats.len())
}

func handleCreateCategory(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var body = Json.parse(req["body"])
    var id = Crypto.uuid()

    var cat = Map()
    cat["id"] = id
    cat["name"] = body["name"]
    cat["slug"] = slugify(body["name"])
    cat["description"] = body["description"]
    cat["createdAt"] = Time.now()
    if cat["description"] == null { cat["description"] = "" }

    saveEntity(CATS_DIR, id, cat)
    log.info("Category created: " + cat["name"])
    return ok(cat)
}

func handleDeleteCategory(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var id = req["params"]["id"]
    if removeEntity(CATS_DIR, id) {
        return ok("deleted")
    }
    return err("category not found")
}

// ── 用户 API ────────────────────────────────────────────────

func handleGetUsers(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var users = listEntities(USERS_DIR)
    var safe = []
    for u in users {
        var s = Map()
        s["id"] = u["id"]
        s["username"] = u["username"]
        s["email"] = u["email"]
        s["role"] = u["role"]
        s["createdAt"] = u["createdAt"]
        safe.push(s)
    }
    return okList(safe, safe.len())
}

func handleCreateUser(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }
    if user["role"] != "admin" { return err("admin only") }

    var body = Json.parse(req["body"])
    var id = Crypto.uuid()

    var u = Map()
    u["id"] = id
    u["username"] = body["username"]
    u["email"] = body["email"]
    u["passwordHash"] = hashPwd(body["password"])
    u["role"] = body["role"]
    u["createdAt"] = Time.now()
    if u["role"] == null { u["role"] = "editor" }

    saveEntity(USERS_DIR, id, u)
    log.info("User created: " + u["username"])
    return ok(u)
}

// ── 统计 API ────────────────────────────────────────────────

func handleStats(req) {
    var user = auth(req)
    if user == null { return err("unauthorized") }

    var posts = listEntities(POSTS_DIR)
    var cats = listEntities(CATS_DIR)
    var users = listEntities(USERS_DIR)

    var published = 0
    var drafts = 0
    for p in posts {
        if p["status"] == "published" {
            published = published + 1
        } else {
            drafts = drafts + 1
        }
    }

    var stats = Map()
    stats["totalPosts"] = posts.len()
    stats["published"] = published
    stats["drafts"] = drafts
    stats["categories"] = cats.len()
    stats["users"] = users.len()
    return ok(stats)
}

// ── API 文档 ────────────────────────────────────────────────

func handleWelcome(req) {
    var info = Map()
    info["name"] = "FluxCMS"
    info["version"] = "1.0.0"
    info["language"] = "Flux"

    var endpoints = []
    endpoints.push("POST /api/auth/login")
    endpoints.push("GET  /api/posts")
    endpoints.push("GET  /api/posts/:id")
    endpoints.push("POST /api/posts")
    endpoints.push("PUT  /api/posts/:id")
    endpoints.push("DELETE /api/posts/:id")
    endpoints.push("GET  /api/categories")
    endpoints.push("POST /api/categories")
    endpoints.push("DELETE /api/categories/:id")
    endpoints.push("GET  /api/users")
    endpoints.push("POST /api/users")
    endpoints.push("GET  /api/stats")
    endpoints.push("GET  /admin")
    info["endpoints"] = endpoints
    return ok(info)
}

// ── 管理面板 HTML ───────────────────────────────────────────

func buildAdminHtml() {
    var h = []
    h.push("<!DOCTYPE html>")
    h.push("<html lang='en'>")
    h.push("<head>")
    h.push("<meta charset='UTF-8'>")
    h.push("<meta name='viewport' content='width=device-width, initial-scale=1.0'>")
    h.push("<title>FluxCMS Admin</title>")
    h.push("<style>")
    h.push("* { margin:0; padding:0; box-sizing:border-box; }")
    h.push("body { font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; background:#f0f2f5; color:#333; }")
    h.push(".login-page { display:flex; justify-content:center; align-items:center; min-height:100vh; }")
    h.push(".login-box { background:#fff; padding:40px; border-radius:12px; box-shadow:0 4px 24px rgba(0,0,0,.1); width:360px; }")
    h.push(".login-box h1 { text-align:center; margin-bottom:24px; color:#1a1a2e; font-size:28px; }")
    h.push(".login-box input { width:100%; padding:12px; margin-bottom:16px; border:1px solid #ddd; border-radius:8px; font-size:14px; }")
    h.push(".login-box button { width:100%; padding:12px; background:#4361ee; color:#fff; border:none; border-radius:8px; font-size:16px; cursor:pointer; }")
    h.push(".login-box button:hover { background:#3a56d4; }")
    h.push(".login-box .err { color:#e63946; font-size:13px; margin-bottom:12px; display:none; }")
    h.push(".app { display:none; }")
    h.push(".sidebar { position:fixed; left:0; top:0; bottom:0; width:220px; background:#1a1a2e; color:#fff; padding:20px 0; }")
    h.push(".sidebar h2 { padding:0 20px 20px; font-size:20px; border-bottom:1px solid #2d2d44; margin-bottom:10px; }")
    h.push(".sidebar a { display:block; padding:12px 20px; color:#a0a0b8; text-decoration:none; font-size:14px; }")
    h.push(".sidebar a:hover, .sidebar a.active { color:#fff; background:#2d2d44; }")
    h.push(".sidebar .logout { position:absolute; bottom:20px; left:0; right:0; padding:12px 20px; color:#e63946; cursor:pointer; }")
    h.push(".main { margin-left:220px; padding:30px; }")
    h.push(".topbar { display:flex; justify-content:space-between; align-items:center; margin-bottom:24px; }")
    h.push(".topbar h1 { font-size:24px; color:#1a1a2e; }")
    h.push(".btn { padding:8px 20px; border:none; border-radius:6px; cursor:pointer; font-size:14px; }")
    h.push(".btn-primary { background:#4361ee; color:#fff; }")
    h.push(".btn-danger { background:#e63946; color:#fff; }")
    h.push(".btn-sm { padding:5px 12px; font-size:12px; }")
    h.push(".stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:16px; margin-bottom:30px; }")
    h.push(".stat-card { background:#fff; padding:24px; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,.06); }")
    h.push(".stat-card .num { font-size:32px; font-weight:700; color:#4361ee; }")
    h.push(".stat-card .label { font-size:13px; color:#888; margin-top:4px; }")
    h.push("table { width:100%; background:#fff; border-radius:10px; overflow:hidden; box-shadow:0 2px 8px rgba(0,0,0,.06); }")
    h.push("th { background:#f8f9fa; padding:14px 16px; text-align:left; font-size:13px; color:#666; }")
    h.push("td { padding:14px 16px; border-top:1px solid #eee; font-size:14px; }")
    h.push(".badge { padding:3px 10px; border-radius:12px; font-size:11px; font-weight:600; }")
    h.push(".badge-pub { background:#d4edda; color:#155724; }")
    h.push(".badge-draft { background:#fff3cd; color:#856404; }")
    h.push(".modal-bg { display:none; position:fixed; inset:0; background:rgba(0,0,0,.5); z-index:100; justify-content:center; align-items:center; }")
    h.push(".modal { background:#fff; padding:30px; border-radius:12px; width:560px; max-height:80vh; overflow-y:auto; }")
    h.push(".modal h2 { margin-bottom:20px; }")
    h.push(".modal label { display:block; margin-bottom:6px; font-size:13px; color:#555; font-weight:600; }")
    h.push(".modal input,.modal select,.modal textarea { width:100%; padding:10px; margin-bottom:16px; border:1px solid #ddd; border-radius:6px; font-size:14px; }")
    h.push(".modal textarea { min-height:150px; resize:vertical; font-family:inherit; }")
    h.push(".modal .actions { display:flex; gap:10px; justify-content:flex-end; }")
    h.push("</style>")
    h.push("</head>")
    h.push("<body>")

    // Login page
    h.push("<div id='loginPage' class='login-page'>")
    h.push("  <div class='login-box'>")
    h.push("    <h1>FluxCMS</h1>")
    h.push("    <div id='loginErr' class='err'></div>")
    h.push("    <input id='loginUser' placeholder='Username'>")
    h.push("    <input id='loginPass' type='password' placeholder='Password'>")
    h.push("    <button onclick='doLogin()'>Sign In</button>")
    h.push("    <p style='text-align:center;margin-top:16px;color:#999;font-size:12px'>Default: admin / admin123</p>")
    h.push("  </div>")
    h.push("</div>")

    // Admin app
    h.push("<div id='adminApp' class='app'>")
    h.push("  <nav class='sidebar'>")
    h.push("    <h2>FluxCMS</h2>")
    h.push("    <a href='#' onclick='showSection(\"dashboard\")' class='active' id='nav-dashboard'>Dashboard</a>")
    h.push("    <a href='#' onclick='showSection(\"posts\")' id='nav-posts'>Posts</a>")
    h.push("    <a href='#' onclick='showSection(\"categories\")' id='nav-categories'>Categories</a>")
    h.push("    <a href='#' onclick='showSection(\"users\")' id='nav-users'>Users</a>")
    h.push("    <a class='logout' onclick='doLogout()'>Logout</a>")
    h.push("  </nav>")
    h.push("  <div class='main'>")

    // Dashboard
    h.push("    <div id='sec-dashboard'>")
    h.push("      <div class='topbar'><h1>Dashboard</h1></div>")
    h.push("      <div class='stats' id='statsGrid'></div>")
    h.push("      <h3 style='margin-bottom:16px'>Recent Posts</h3>")
    h.push("      <table><thead><tr><th>Title</th><th>Category</th><th>Status</th><th>Author</th></tr></thead>")
    h.push("      <tbody id='recentPosts'></tbody></table>")
    h.push("    </div>")

    // Posts
    h.push("    <div id='sec-posts' style='display:none'>")
    h.push("      <div class='topbar'><h1>Posts</h1><button class='btn btn-primary' onclick='openPostModal()'>New Post</button></div>")
    h.push("      <table><thead><tr><th>Title</th><th>Category</th><th>Status</th><th>Author</th><th>Actions</th></tr></thead>")
    h.push("      <tbody id='postsList'></tbody></table>")
    h.push("    </div>")

    // Categories
    h.push("    <div id='sec-categories' style='display:none'>")
    h.push("      <div class='topbar'><h1>Categories</h1><button class='btn btn-primary' onclick='openCatModal()'>New Category</button></div>")
    h.push("      <table><thead><tr><th>Name</th><th>Slug</th><th>Description</th><th>Actions</th></tr></thead>")
    h.push("      <tbody id='catsList'></tbody></table>")
    h.push("    </div>")

    // Users
    h.push("    <div id='sec-users' style='display:none'>")
    h.push("      <div class='topbar'><h1>Users</h1></div>")
    h.push("      <table><thead><tr><th>Username</th><th>Email</th><th>Role</th></tr></thead>")
    h.push("      <tbody id='usersList'></tbody></table>")
    h.push("    </div>")

    h.push("  </div>")
    h.push("</div>")

    // Post modal
    h.push("<div id='postModal' class='modal-bg'>")
    h.push("  <div class='modal'>")
    h.push("    <h2 id='postModalTitle'>New Post</h2>")
    h.push("    <input type='hidden' id='postId'>")
    h.push("    <label>Title</label><input id='postTitleInput'>")
    h.push("    <label>Category</label><select id='postCatSelect'></select>")
    h.push("    <label>Excerpt</label><input id='postExcerpt'>")
    h.push("    <label>Content</label><textarea id='postContent'></textarea>")
    h.push("    <label>Status</label><select id='postStatus'><option value='draft'>Draft</option><option value='published'>Published</option></select>")
    h.push("    <div class='actions'>")
    h.push("      <button class='btn' onclick='closePostModal()'>Cancel</button>")
    h.push("      <button class='btn btn-primary' onclick='savePost()'>Save</button>")
    h.push("    </div>")
    h.push("  </div>")
    h.push("</div>")

    // Category modal
    h.push("<div id='catModal' class='modal-bg'>")
    h.push("  <div class='modal'>")
    h.push("    <h2>New Category</h2>")
    h.push("    <label>Name</label><input id='catName'>")
    h.push("    <label>Description</label><input id='catDesc'>")
    h.push("    <div class='actions'>")
    h.push("      <button class='btn' onclick='closeCatModal()'>Cancel</button>")
    h.push("      <button class='btn btn-primary' onclick='saveCat()'>Save</button>")
    h.push("    </div>")
    h.push("  </div>")
    h.push("</div>")

    // JavaScript
    h.push("<script>")
    h.push("let token = localStorage.getItem('cms_token');")
    h.push("if(token) { document.getElementById('loginPage').style.display='none'; document.getElementById('adminApp').style.display='block'; loadDashboard(); }")
    h.push("")
    h.push("function api(method, path, body) {")
    h.push("  const opts = { method, headers:{'Content-Type':'application/json'} };")
    h.push("  if(token) opts.headers['Authorization'] = 'Bearer '+token;")
    h.push("  if(body) opts.body = JSON.stringify(body);")
    h.push("  return fetch(path, opts).then(r=>r.json());")
    h.push("}")
    h.push("")
    h.push("function doLogin() {")
    h.push("  const u=document.getElementById('loginUser').value, p=document.getElementById('loginPass').value;")
    h.push("  api('POST','/api/auth/login',{username:u,password:p}).then(r=>{")
    h.push("    if(r.success){token=r.data.token;localStorage.setItem('cms_token',token);document.getElementById('loginPage').style.display='none';document.getElementById('adminApp').style.display='block';loadDashboard();}")
    h.push("    else{const e=document.getElementById('loginErr');e.textContent=r.error;e.style.display='block';}")
    h.push("  });")
    h.push("}")
    h.push("")
    h.push("function doLogout(){token=null;localStorage.removeItem('cms_token');location.reload();}")
    h.push("")
    h.push("function showSection(name){")
    h.push("  ['dashboard','posts','categories','users'].forEach(s=>{")
    h.push("    document.getElementById('sec-'+s).style.display=s===name?'block':'none';")
    h.push("    const nav=document.getElementById('nav-'+s); if(nav) nav.className=s===name?'active':'';")
    h.push("  });")
    h.push("  if(name==='dashboard') loadDashboard();")
    h.push("  if(name==='posts') loadPosts();")
    h.push("  if(name==='categories') loadCats();")
    h.push("  if(name==='users') loadUsers();")
    h.push("}")
    h.push("")
    h.push("function loadDashboard(){")
    h.push("  api('GET','/api/stats').then(r=>{")
    h.push("    if(!r.success) return;")
    h.push("    const d=r.data, g=document.getElementById('statsGrid');")
    h.push("    g.innerHTML='<div class=\"stat-card\"><div class=\"num\">'+d.totalPosts+'</div><div class=\"label\">Total Posts</div></div>'")
    h.push("      +'<div class=\"stat-card\"><div class=\"num\">'+d.published+'</div><div class=\"label\">Published</div></div>'")
    h.push("      +'<div class=\"stat-card\"><div class=\"num\">'+d.drafts+'</div><div class=\"label\">Drafts</div></div>'")
    h.push("      +'<div class=\"stat-card\"><div class=\"num\">'+d.categories+'</div><div class=\"label\">Categories</div></div>'")
    h.push("      +'<div class=\"stat-card\"><div class=\"num\">'+d.users+'</div><div class=\"label\">Users</div></div>';")
    h.push("  });")
    h.push("  api('GET','/api/posts?status=published').then(r=>{")
    h.push("    if(!r.success) return;")
    h.push("    const tb=document.getElementById('recentPosts'); tb.innerHTML='';")
    h.push("    r.data.slice(0,5).forEach(p=>{")
    h.push("      tb.innerHTML+='<tr><td>'+p.title+'</td><td>'+(p.category||'-')+'</td><td><span class=\"badge badge-pub\">published</span></td><td>'+p.author+'</td></tr>';")
    h.push("    });")
    h.push("  });")
    h.push("}")
    h.push("")
    h.push("function loadPosts(){")
    h.push("  api('GET','/api/posts').then(r=>{")
    h.push("    if(!r.success) return;")
    h.push("    const tb=document.getElementById('postsList'); tb.innerHTML='';")
    h.push("    r.data.forEach(p=>{")
    h.push("      const badge = p.status==='published'?'badge-pub':'badge-draft';")
    h.push("      tb.innerHTML+='<tr><td>'+p.title+'</td><td>'+(p.category||'-')+'</td><td><span class=\"badge '+badge+'\">'+p.status+'</span></td><td>'+p.author+'</td>'")
    h.push("        +'<td><button class=\"btn btn-primary btn-sm\" onclick=\"editPost(\\''+p.id+'\\')\" >Edit</button> '")
    h.push("        +'<button class=\"btn btn-danger btn-sm\" onclick=\"delPost(\\''+p.id+'\\')\" >Del</button></td></tr>';")
    h.push("    });")
    h.push("  });")
    h.push("}")
    h.push("")
    h.push("function loadCats(){")
    h.push("  api('GET','/api/categories').then(r=>{")
    h.push("    if(!r.success) return;")
    h.push("    const tb=document.getElementById('catsList'); tb.innerHTML='';")
    h.push("    r.data.forEach(c=>{")
    h.push("      tb.innerHTML+='<tr><td>'+c.name+'</td><td>'+c.slug+'</td><td>'+(c.description||'-')+'</td>'")
    h.push("        +'<td><button class=\"btn btn-danger btn-sm\" onclick=\"delCat(\\''+c.id+'\\')\" >Del</button></td></tr>';")
    h.push("    });")
    h.push("  });")
    h.push("}")
    h.push("")
    h.push("function loadUsers(){")
    h.push("  api('GET','/api/users').then(r=>{")
    h.push("    if(!r.success) return;")
    h.push("    const tb=document.getElementById('usersList'); tb.innerHTML='';")
    h.push("    r.data.forEach(u=>{")
    h.push("      tb.innerHTML+='<tr><td>'+u.username+'</td><td>'+(u.email||'-')+'</td><td>'+u.role+'</td></tr>';")
    h.push("    });")
    h.push("  });")
    h.push("}")
    h.push("")
    h.push("function openPostModal(id){")
    h.push("  document.getElementById('postId').value=id||'';")
    h.push("  document.getElementById('postModalTitle').textContent=id?'Edit Post':'New Post';")
    h.push("  document.getElementById('postTitleInput').value='';")
    h.push("  document.getElementById('postExcerpt').value='';")
    h.push("  document.getElementById('postContent').value='';")
    h.push("  document.getElementById('postStatus').value='draft';")
    h.push("  api('GET','/api/categories').then(r=>{")
    h.push("    const sel=document.getElementById('postCatSelect'); sel.innerHTML='<option value=\"\">-- Select --</option>';")
    h.push("    if(r.success) r.data.forEach(c=>{ sel.innerHTML+='<option value=\"'+c.name+'\">'+c.name+'</option>'; });")
    h.push("  });")
    h.push("  if(id){")
    h.push("    api('GET','/api/posts/'+id).then(r=>{")
    h.push("      if(!r.success) return;")
    h.push("      document.getElementById('postTitleInput').value=r.data.title;")
    h.push("      document.getElementById('postExcerpt').value=r.data.excerpt||'';")
    h.push("      document.getElementById('postContent').value=r.data.content||'';")
    h.push("      document.getElementById('postStatus').value=r.data.status;")
    h.push("      document.getElementById('postCatSelect').value=r.data.category||'';")
    h.push("    });")
    h.push("  }")
    h.push("  document.getElementById('postModal').style.display='flex';")
    h.push("}")
    h.push("")
    h.push("function closePostModal(){ document.getElementById('postModal').style.display='none'; }")
    h.push("function closeCatModal(){ document.getElementById('catModal').style.display='none'; }")
    h.push("function openCatModal(){ document.getElementById('catName').value=''; document.getElementById('catDesc').value=''; document.getElementById('catModal').style.display='flex'; }")
    h.push("")
    h.push("function savePost(){")
    h.push("  const id=document.getElementById('postId').value;")
    h.push("  const data={title:document.getElementById('postTitleInput').value,content:document.getElementById('postContent').value,excerpt:document.getElementById('postExcerpt').value,category:document.getElementById('postCatSelect').value,status:document.getElementById('postStatus').value};")
    h.push("  const method=id?'PUT':'POST', url=id?'/api/posts/'+id:'/api/posts';")
    h.push("  api(method,url,data).then(r=>{ if(r.success){closePostModal();loadPosts();} else alert(r.error); });")
    h.push("}")
    h.push("")
    h.push("function saveCat(){")
    h.push("  const data={name:document.getElementById('catName').value,description:document.getElementById('catDesc').value};")
    h.push("  api('POST','/api/categories',data).then(r=>{ if(r.success){closeCatModal();loadCats();} else alert(r.error); });")
    h.push("}")
    h.push("")
    h.push("function editPost(id){ openPostModal(id); }")
    h.push("function delPost(id){ if(confirm('Delete this post?')) api('DELETE','/api/posts/'+id).then(()=>loadPosts()); }")
    h.push("function delCat(id){ if(confirm('Delete this category?')) api('DELETE','/api/categories/'+id).then(()=>loadCats()); }")
    h.push("</script>")
    h.push("</body>")
    h.push("</html>")

    return h.join("\n")
}

func handleAdmin(req) {
    return buildAdminHtml()
}

// ── 初始化示例数据 ──────────────────────────────────────────

func initSampleData() {
    var users = listEntities(USERS_DIR)
    if users.len() > 0 { return }

    log.info("Initializing sample data...")

    // 默认管理员
    var adminId = Crypto.uuid()
    var admin = Map()
    admin["id"] = adminId
    admin["username"] = "admin"
    admin["email"] = "admin@fluxcms.dev"
    admin["passwordHash"] = hashPwd("admin123")
    admin["role"] = "admin"
    admin["createdAt"] = Time.now()
    saveEntity(USERS_DIR, adminId, admin)

    // 示例分类
    var cats = ["Blog", "News", "Tutorial"]
    var catNames = []
    for name in cats {
        var catId = Crypto.uuid()
        var cat = Map()
        cat["id"] = catId
        cat["name"] = name
        cat["slug"] = slugify(name)
        cat["description"] = name + " articles"
        cat["createdAt"] = Time.now()
        saveEntity(CATS_DIR, catId, cat)
        catNames.push(name)
    }

    // 示例文章
    var postId = Crypto.uuid()
    var post = Map()
    post["id"] = postId
    post["title"] = "Welcome to FluxCMS"
    post["slug"] = "welcome-to-fluxcms"
    post["content"] = "This is the first post created by FluxCMS, a content management system built entirely in the Flux programming language. Flux features hot-reload, persistent state, and a built-in HTTP server."
    post["excerpt"] = "Getting started with FluxCMS"
    post["category"] = "Blog"
    post["tags"] = ["flux", "cms", "welcome"]
    post["status"] = "published"
    post["author"] = "admin"
    post["createdAt"] = Time.now()
    post["updatedAt"] = Time.now()
    saveEntity(POSTS_DIR, postId, post)

    var post2Id = Crypto.uuid()
    var post2 = Map()
    post2["id"] = post2Id
    post2["title"] = "Flux Language Features"
    post2["slug"] = "flux-language-features"
    post2["content"] = "Flux supports modules, persistent state, hot-reload, string interpolation, structs, interfaces, enums, and much more. It compiles with C++17 and has zero external dependencies."
    post2["excerpt"] = "An overview of Flux language features"
    post2["category"] = "Tutorial"
    post2["tags"] = ["flux", "tutorial", "features"]
    post2["status"] = "published"
    post2["author"] = "admin"
    post2["createdAt"] = Time.now()
    post2["updatedAt"] = Time.now()
    saveEntity(POSTS_DIR, post2Id, post2)

    var post3Id = Crypto.uuid()
    var post3 = Map()
    post3["id"] = post3Id
    post3["title"] = "Building Web Apps with Flux"
    post3["slug"] = "building-web-apps-with-flux"
    post3["content"] = "Using the Server module, you can build full HTTP applications in Flux. Support for GET, POST, PUT, DELETE routes with dynamic path parameters."
    post3["excerpt"] = "How to build web applications"
    post3["category"] = "Tutorial"
    post3["tags"] = ["flux", "web", "server"]
    post3["status"] = "draft"
    post3["author"] = "admin"
    post3["createdAt"] = Time.now()
    post3["updatedAt"] = Time.now()
    saveEntity(POSTS_DIR, post3Id, post3)

    log.info("Sample data created: 1 admin user, 3 categories, 3 posts")
}

initSampleData()

// ── 服务器路由注册 ──────────────────────────────────────────

var app = Server.new(PORT)

// 管理面板
Server.get(app, "/admin", handleAdmin)

// API 文档
Server.get(app, "/api", handleWelcome)

// 认证
Server.post(app, "/api/auth/login", handleLogin)

// 文章
Server.get(app, "/api/posts", handleGetPosts)
Server.get(app, "/api/posts/:id", handleGetPost)
Server.post(app, "/api/posts", handleCreatePost)
Server.put(app, "/api/posts/:id", handleUpdatePost)
Server.delete(app, "/api/posts/:id", handleDeletePost)

// 分类
Server.get(app, "/api/categories", handleGetCategories)
Server.post(app, "/api/categories", handleCreateCategory)
Server.delete(app, "/api/categories/:id", handleDeleteCategory)

// 用户
Server.get(app, "/api/users", handleGetUsers)
Server.post(app, "/api/users", handleCreateUser)

// 统计
Server.get(app, "/api/stats", handleStats)

// ── 启动 ────────────────────────────────────────────────────
print("╔════════════════════════════════════════╗")
print("║         FluxCMS v1.0.0                 ║")
print("║   Admin:  http://localhost:" + str(PORT) + "/admin  ║")
print("║   API:    http://localhost:" + str(PORT) + "/api    ║")
print("║   Login:  admin / admin123             ║")
print("╚════════════════════════════════════════╝")

Server.listen(app)
