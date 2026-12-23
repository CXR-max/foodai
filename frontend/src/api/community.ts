// 社区接口（仅移动端使用）：帖子 / 评论 / 好友 / 私聊 / 未读
import { del, get, patch, post } from './http'

export interface Author {
  id: number
  uid: number
  nickname: string
  avatar_url?: string | null
}

export interface Media {
  type: 'image' | 'video'
  url: string
  w?: number
  h?: number
  duration?: number
}

export interface Post {
  id: number
  body: string
  media_type: 'none' | 'image' | 'video'
  media: Media[]
  visibility: 'public' | 'friends'
  like_count: number
  comment_count: number
  liked: boolean
  is_mine: boolean
  created_at: string | null
  author: Author
}

export type CommentMode = 'preview' | 'latest' | 'hot'

export interface Reply {
  id: number
  body: string
  like_count: number
  liked: boolean
  is_mine: boolean
  created_at: string | null
  author: Author
  reply_to: Author | null
}

export interface Comment extends Reply {
  post_id: number
  parent_id: number | null
  replies: Reply[]
  reply_count: number
}

export interface CommentPage {
  mode: CommentMode
  items: Comment[]
  total: number
  total_all: number
  page: number
  has_more: boolean
}

export interface UserCard extends Author {
  bio?: string | null
  relation: 'self' | 'friend' | 'outgoing' | 'incoming' | 'none'
  is_friend?: boolean
}

export interface UserProfile extends UserCard {
  post_count: number
  like_count: number
  friend_count: number
  is_me: boolean
}

export interface FriendItem extends Author {
  bio?: string | null
  conversation_id: number | null
  last_message: string
  last_message_at: string | null
  unread: number
}

export interface FriendRequestItem {
  id: number
  message: string
  created_at: string | null
  user: Author
}

export interface Conversation {
  id: number
  peer: Author
  last_message: string
  last_message_at: string | null
  unread: number
}

export interface ChatMessage {
  id: number
  body: string
  is_mine: boolean
  created_at: string | null
  read_at?: string | null
}

// ---------- 帖子 ----------
export const getFeed = (params: {
  tab?: 'latest' | 'friends'
  cursor?: number | null
  limit?: number
  author_uid?: number
  q?: string
}) => get<{ items: Post[]; next_cursor: number | null; has_more: boolean }>('/community/posts', params)

export const getPost = (id: number) => get<Post>(`/community/posts/${id}`)

export const deletePost = (id: number) => del<{ ok: boolean }>(`/community/posts/${id}`)

export const likePost = (id: number) =>
  post<{ liked: boolean; like_count: number }>(`/community/posts/${id}/like`)

/** 发帖：正文 + 最多 9 张图 或 1 段视频（二者互斥），可配「仅好友可见」 */
export function createPost(opts: {
  body: string
  visibility: 'public' | 'friends'
  images?: File[]
  video?: File | null
}) {
  const fd = new FormData()
  fd.append('body', opts.body)
  fd.append('visibility', opts.visibility)
  for (const f of opts.images || []) fd.append('images', f)
  if (opts.video) fd.append('video', opts.video)
  // 视频可能几十兆，上传超时要放宽
  return post<Post>('/community/posts', fd, { timeout: 300000 })
}

// ---------- 评论 ----------
export const getComments = (postId: number, params: { mode: CommentMode; page?: number }) =>
  get<CommentPage>(`/community/posts/${postId}/comments`, params)

export const addComment = (postId: number, body: string, parentId?: number | null, replyTo?: number | null) =>
  post<Comment>(`/community/posts/${postId}/comments`, {
    body,
    parent_id: parentId ?? null,
    reply_to_user_id: replyTo ?? null,
  })

export const deleteComment = (id: number) => del<{ ok: boolean }>(`/community/comments/${id}`)

export const likeComment = (id: number) =>
  post<{ liked: boolean; like_count: number }>(`/community/comments/${id}/like`)

export const getReplies = (commentId: number, page = 1) =>
  get<{ items: Reply[]; total: number; has_more: boolean }>(
    `/community/comments/${commentId}/replies`, { page },
  )

// ---------- 用户 ----------
export const searchUsers = (q: string) =>
  get<{ items: UserCard[] }>('/community/users/search', { q })

export const getUserProfile = (uid: number) => get<UserProfile>(`/community/users/${uid}`)

export const updateMe = (data: { nickname?: string; bio?: string; avatar_url?: string }) =>
  patch<Author>('/community/me', data)

/** 更换头像：上传图片，后端裁成 256px 正方形并回写资料 */
export function uploadAvatar(file: File) {
  const fd = new FormData()
  fd.append('file', file)
  return post<Author>('/community/me/avatar', fd, { timeout: 60000 })
}

// ---------- 好友 ----------
export const sendFriendRequest = (uid: number, message = '') =>
  post<{ ok: boolean; status: string }>(`/community/friends/requests/${uid}`, { message })

export const getFriendRequests = () =>
  get<{ items: FriendRequestItem[] }>('/community/friends/requests')

export const acceptFriendRequest = (id: number) =>
  post<{ ok: boolean }>(`/community/friends/requests/${id}/accept`)

export const rejectFriendRequest = (id: number) =>
  post<{ ok: boolean }>(`/community/friends/requests/${id}/reject`)

export const getFriends = () => get<{ items: FriendItem[] }>('/community/friends')

export const unfriend = (uid: number) => del<{ ok: boolean }>(`/community/friends/${uid}`)

// ---------- 私聊 ----------
export const getConversations = () => get<{ items: Conversation[] }>('/community/conversations')

export const openConversation = (uid: number) =>
  post<{ conversation_id: number; peer: Author }>(`/community/conversations/with/${uid}`)

export const getMessages = (cid: number, beforeId?: number | null) =>
  get<{ items: ChatMessage[]; has_more: boolean; peer: Author }>(
    `/community/conversations/${cid}/messages`, { before_id: beforeId ?? null },
  )

export const sendMessage = (cid: number, body: string) =>
  post<ChatMessage>(`/community/conversations/${cid}/messages`, { body })

export const readConversation = (cid: number) =>
  post<{ ok: boolean }>(`/community/conversations/${cid}/read`)

export const getUnread = () =>
  get<{ messages: number; friend_requests: number; total: number }>('/community/unread')
